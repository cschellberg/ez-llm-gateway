"""SQLAlchemy engine, session factory and database helpers."""
from collections.abc import Iterator
from pathlib import Path

from sqlalchemy import JSON, Double, bindparam, create_engine, inspect, text
from sqlalchemy.engine import URL, make_url
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from ez_llm_gateway.config import get_settings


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
    _drop_removed_columns()


# Columns that older versions created and that are gone from the models (create_all never drops).
_REMOVED_COLUMNS = {
    "gateway_model_metrics": ["last_error_message"],  # moved to gateway_errors
    "llm_models": [
        "costs",  # split into input_cost and output_cost by _split_llm_costs
        "model_type",  # became the list model_types in _convert_model_type_to_list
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
