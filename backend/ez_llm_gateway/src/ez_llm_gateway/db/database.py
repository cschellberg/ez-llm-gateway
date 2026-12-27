"""SQLAlchemy engine, session factory and database helpers."""
import logging
from collections.abc import Iterator
from pathlib import Path

from sqlalchemy import JSON, Double, bindparam, create_engine, inspect, text
from sqlalchemy.engine import URL, make_url
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from ez_llm_gateway.config import get_settings


logger = logging.getLogger(__name__)


class Base(DeclarativeBase):
    """Base class for ORM models (see db/models.py)."""


DATABASE_URL: URL = make_url(get_settings().database_url)


def _connect_args(url: URL) -> dict:
    return {"check_same_thread": False} if url.get_backend_name() == "sqlite" else {}


engine = create_engine(
    DATABASE_URL,
    echo=get_settings().database_echo,
    pool_pre_ping=True,
    connect_args=_connect_args(DATABASE_URL),
)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def create_database() -> None:
    """Create the configured database if it does not exist yet.

    SQLite: creates the db directory; the file is created on first connection.
    PostgreSQL / MySQL: connects to the server and issues CREATE DATABASE if needed.
    """
    url = DATABASE_URL
    backend = url.get_backend_name()

    if backend == "sqlite":
        if url.database and url.database != ":memory:":
            Path(url.database).parent.mkdir(parents=True, exist_ok=True)
        with engine.connect():
            pass
        return

    name = url.database
    if backend == "postgresql":
        server_url = url.set(database="postgres")
        exists_sql = text("SELECT 1 FROM pg_database WHERE datname = :name")
        create_sql = f'CREATE DATABASE "{name}"'
    elif backend == "mysql":
        server_url = url.set(database=None)
        exists_sql = text("SELECT 1 FROM information_schema.schemata WHERE schema_name = :name")
        create_sql = f"CREATE DATABASE `{name}`"
    else:
        raise ValueError(f"Unsupported database backend: {backend}")

    server_engine = create_engine(server_url, isolation_level="AUTOCOMMIT")
    try:
        with server_engine.connect() as conn:
            if conn.execute(exists_sql, {"name": name}).scalar() is None:
                conn.execute(text(create_sql))
    finally:
        server_engine.dispose()


def init_db() -> None:
    """Create the database and any tables registered on Base."""
    import ez_llm_gateway.db.gateway_models  # noqa: F401  (cache-invalidation listeners)
    import ez_llm_gateway.db.models  # noqa: F401  (registers models on Base.metadata, incl. metrics)

    create_database()
    Base.metadata.create_all(bind=engine)
    _split_llm_costs()
    _convert_model_type_to_list()
    _add_reasoning_columns()
    _link_models_to_providers()
    _move_keys_to_providers()
    _correct_provider_urls()
    _drop_removed_columns()


# Columns that older versions created and that are gone from the models (create_all never drops).
_REMOVED_COLUMNS = {
    "gateway_model_metrics": ["last_error_message"],  # moved to gateway_errors
    "gateway_models": ["model_api_key"],  # moved to llm_providers.api_key by _move_keys_to_providers
    "llm_models": [
        "costs",  # split into input_cost and output_cost by _split_llm_costs
        "model_type",  # became the list model_types in _convert_model_type_to_list
        "model_url",  # replaced by the provider's external_url in _link_models_to_providers
    ],
}


def _split_llm_costs() -> None:
    """Older versions kept prices as free text in llm_models.costs: fill input_cost/output_cost from it."""
    columns = {c["name"] for c in inspect(engine).get_columns("llm_models")}
    if "costs" not in columns:
        return
    from ez_llm_gateway.pricing import parse_costs

    double = Double().compile(dialect=engine.dialect)
    with engine.begin() as conn:
        for column in ("input_cost", "output_cost"):
            if column not in columns:
                conn.execute(text(f"ALTER TABLE llm_models ADD COLUMN {column} {double}"))
        for row_id, costs in conn.execute(text("SELECT id, costs FROM llm_models")).all():
            input_cost, output_cost = parse_costs(costs or "")
            conn.execute(
                text("UPDATE llm_models SET input_cost = :input_cost, output_cost = :output_cost WHERE id = :id"),
                {"input_cost": input_cost, "output_cost": output_cost, "id": row_id},
            )


def _convert_model_type_to_list() -> None:
    """Older versions allowed one type per model (llm_models.model_type): make it the list model_types."""
    columns = {c["name"] for c in inspect(engine).get_columns("llm_models")}
    if "model_type" not in columns:
        return
    json_type = JSON().compile(dialect=engine.dialect)
    update = text("UPDATE llm_models SET model_types = :types WHERE id = :id").bindparams(
        bindparam("types", type_=JSON)
    )
    with engine.begin() as conn:
        if "model_types" not in columns:
            conn.execute(text(f"ALTER TABLE llm_models ADD COLUMN model_types {json_type}"))
        for row_id, model_type in conn.execute(text("SELECT id, model_type FROM llm_models")).all():
            conn.execute(update, {"types": [model_type], "id": row_id})


def _add_reasoning_columns() -> None:
    """Add the reasoning price and token count to tables created by older versions."""
    double = Double().compile(dialect=engine.dialect)
    inspector = inspect(engine)
    with engine.begin() as conn:
        for table, column, definition in (
            ("llm_models", "text_reason_output_cost", f"{double} DEFAULT 0 NOT NULL"),
            ("gateway_token_consumption", "text_reasoning_output_tokens", "INTEGER"),
        ):
            if column not in {c["name"] for c in inspector.get_columns(table)}:
                conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {column} {definition}"))


def _link_models_to_providers() -> None:
    """Older versions kept a URL per model (llm_models.model_url): give every model a provider instead."""
    columns = {c["name"] for c in inspect(engine).get_columns("llm_models")}
    if "model_url" not in columns:
        return
    from ez_llm_gateway.graph.providers import infer_provider

    with engine.begin() as conn:
        if "provider_id" not in columns:
            reference = "REFERENCES llm_providers (id)"
            if engine.dialect.name == "sqlite":  # can only add a foreign key along with its column
                conn.execute(text(f"ALTER TABLE llm_models ADD COLUMN provider_id INTEGER {reference}"))
            else:
                conn.execute(text("ALTER TABLE llm_models ADD COLUMN provider_id INTEGER"))
                conn.execute(text(f"ALTER TABLE llm_models ADD FOREIGN KEY (provider_id) {reference}"))
            conn.execute(text("CREATE INDEX ix_llm_models_provider_id ON llm_models (provider_id)"))
        ids = {
            name.lower(): row_id
            for row_id, name in conn.execute(text("SELECT id, provider_name FROM llm_providers"))
        }
        unlinked = text("SELECT id, model_name, model_url FROM llm_models WHERE provider_id IS NULL ORDER BY model_name")
        for row_id, model_name, model_url in conn.execute(unlinked).all():
            name, url = infer_provider(model_name, model_url or "")
            if name.lower() not in ids:
                conn.execute(
                    text("INSERT INTO llm_providers (provider_name, external_url, api_key) VALUES (:name, :url, '')"),
                    {"name": name, "url": url},
                )
                ids[name.lower()] = conn.execute(
                    text("SELECT id FROM llm_providers WHERE provider_name = :name"), {"name": name}
                ).scalar_one()
            conn.execute(
                text("UPDATE llm_models SET provider_id = :provider WHERE id = :id"),
                {"provider": ids[name.lower()], "id": row_id},
            )


def _move_keys_to_providers() -> None:
    """Older versions kept an API key per gateway model: give each provider without a key its models' key."""
    if "model_api_key" not in {c["name"] for c in inspect(engine).get_columns("gateway_models")}:
        return
    query = text(
        "SELECT p.id, p.provider_name, p.api_key, m.model_name, g.model_api_key FROM gateway_models g "
        "JOIN llm_models m ON m.id = g.llm_model_id JOIN llm_providers p ON p.id = m.provider_id "
        "WHERE g.model_api_key <> '' ORDER BY g.id DESC"
    )
    with engine.begin() as conn:
        keys: dict[int, str] = {}
        for provider_id, provider_name, provider_key, model_name, model_key in conn.execute(query).all():
            if provider_id not in keys:
                keys[provider_id] = provider_key or model_key  # its own, else that of the model added last
                if not provider_key:
                    conn.execute(
                        text("UPDATE llm_providers SET api_key = :key WHERE id = :id"),
                        {"key": model_key, "id": provider_id},
                    )
            if model_key != keys[provider_id]:
                logger.warning(
                    "%s had a different API key than its provider %s; it now uses the provider's",
                    model_name,
                    provider_name,
                )


# external_url first held the page where the provider's API keys are created: page -> base URL of its API.
_KEY_PAGES = {
    "https://platform.openai.com/api-keys": "https://api.openai.com/v1",
    "https://platform.claude.com/keys/api-keys": "https://api.anthropic.com/v1/",
    "https://aistudio.google.com/api-keys": "https://generativelanguage.googleapis.com/v1beta/openai/",
    "https://console.mistral.ai/api-keys": "https://api.mistral.ai/v1",
    "https://console.x.ai/team/default/api-keys": "https://api.x.ai/v1",
}


def _correct_provider_urls() -> None:
    with engine.begin() as conn:
        for page, base_url in _KEY_PAGES.items():
            conn.execute(
                text("UPDATE llm_providers SET external_url = :base_url WHERE external_url = :page"),
                {"base_url": base_url, "page": page},
            )


def _drop_removed_columns() -> None:
    inspector = inspect(engine)
    with engine.begin() as conn:
        for table, columns in _REMOVED_COLUMNS.items():
            existing = {c["name"] for c in inspector.get_columns(table)}
            for column in columns:
                if column in existing:
                    conn.execute(text(f"ALTER TABLE {table} DROP COLUMN {column}"))


def get_session() -> Iterator[Session]:
    """FastAPI dependency yielding a database session."""
    with SessionLocal() as session:
        yield session


def check_connection() -> bool:
    """Return True if a trivial query succeeds against the configured database."""
    with engine.connect() as conn:
        return conn.execute(text("SELECT 1")).scalar_one() == 1
