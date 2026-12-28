"""SQLAlchemy engine, session factory and database helpers."""
from collections.abc import Iterator
from pathlib import Path

from sqlalchemy import create_engine, text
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


def get_session() -> Iterator[Session]:
    """FastAPI dependency yielding a database session."""
    with SessionLocal() as session:
        yield session


def check_connection() -> bool:
    """Return True if a trivial query succeeds against the configured database."""
    with engine.connect() as conn:
        return conn.execute(text("SELECT 1")).scalar_one() == 1
