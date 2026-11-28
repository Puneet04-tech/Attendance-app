"""Database engine, session factory and connection lifecycle."""

from __future__ import annotations

from contextlib import contextmanager
from typing import Iterator

from sqlalchemy import create_engine, event, inspect
from sqlalchemy.orm import Session, declarative_base, sessionmaker

from .config import settings

Base = declarative_base()


def _engine_kwargs() -> dict:
    if settings.database_url.startswith("sqlite"):
        # SQLite allows a single writer, so a burst queues on the file. Fail
        # fast (short timeouts) and let the scan endpoint retry instead of
        # holding a pooled connection for 30 s while 150 phones wait.
        # One connection per request thread (Uvicorn runs 40): a thread that
        # waits for a connection while holding one is how a burst deadlocks.
        return {
            "connect_args": {"check_same_thread": False, "timeout": 15.0},
            "pool_size": 40,
            "max_overflow": 10,
            "pool_timeout": 10,
        }
    # One pooled connection per request thread (Uvicorn runs 40), so a cold
    # classroom burst never waits on the pool. LIFO keeps idle connections from
    # piling up, which matters for a serverless Postgres that autosuspends.
    return {
        "pool_size": 20,
        "max_overflow": 20,
        "pool_timeout": 5,
        "pool_recycle": 1800,
        "pool_pre_ping": True,
        "pool_use_lifo": True,
        "connect_args": {"connect_timeout": 10},
    }


engine = create_engine(settings.database_url, future=True, **_engine_kwargs())


if settings.database_url.startswith("sqlite"):

    @event.listens_for(engine, "connect")
    def _sqlite_pragmas(dbapi_connection, _connection_record) -> None:  # pragma: no cover
        # journal_mode is persisted in the file and set once in init_db();
        # taking that lock on every new connection throttles a scan burst.
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA synchronous=NORMAL")
        cursor.execute("PRAGMA busy_timeout=15000")
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()


SessionLocal = sessionmaker(
    bind=engine,
    autoflush=False,
    autocommit=False,
    expire_on_commit=False,
    future=True,
)


def get_db() -> Iterator[Session]:
    """FastAPI dependency: one session per request."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


@contextmanager
def session_scope() -> Iterator[Session]:
    """Transactional session for scripts, background tasks and startup."""
    db = SessionLocal()
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def _add_emp_id_column() -> None:
    """Add ``users.emp_id`` to a database created before employee IDs existed.

    ``create_all`` only creates missing tables, so an existing deployment needs
    this one additive statement. It is idempotent and works on SQLite and
    PostgreSQL alike.
    """
    inspector = inspect(engine)
    if "users" not in inspector.get_table_names():
        return
    if "emp_id" in {column["name"] for column in inspector.get_columns("users")}:
        return
    with engine.begin() as connection:
        connection.exec_driver_sql("ALTER TABLE users ADD COLUMN emp_id VARCHAR(16)")
        connection.exec_driver_sql(
            "CREATE UNIQUE INDEX IF NOT EXISTS ix_users_emp_id ON users (emp_id)"
        )


def init_db() -> None:
    from . import models  # noqa: F401  (registers the mappers)

    if settings.database_url.startswith("sqlite"):
        with engine.begin() as connection:
            connection.exec_driver_sql("PRAGMA journal_mode=WAL")
    Base.metadata.create_all(bind=engine)
    _add_emp_id_column()
