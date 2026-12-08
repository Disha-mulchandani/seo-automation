"""SQLAlchemy engine, connection lifecycle, and session management."""

from __future__ import annotations

from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path
from threading import Lock
from typing import Any

from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine, make_url
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

import app.config


class DatabaseError(Exception):
    """Base exception raised when a database connection or query fails."""


class SerializationError(DatabaseError):
    """Raised when audit data cannot be serialized or deserialized safely."""


class Base(DeclarativeBase):
    """Shared SQLAlchemy ORM declarative base."""


_ENGINE_LOCK = Lock()
_ENGINES: dict[str, Engine] = {}
_SESSION_FACTORIES: dict[str, sessionmaker[Session]] = {}


def _ensure_sqlite_directory(database_url: str) -> None:
    """Create parent directory for file-backed SQLite databases if needed."""
    parsed = make_url(database_url)
    if parsed.get_backend_name() != "sqlite":
        return
    db_path = parsed.database
    if db_path and db_path != ":memory:" and not db_path.startswith("file:"):
        Path(db_path).expanduser().resolve().parent.mkdir(parents=True, exist_ok=True)


def _attach_sqlite_pragmas(engine: Engine, is_memory: bool) -> None:
    """Configure SQLite foreign key enforcement and WAL mode on connect."""

    @event.listens_for(engine, "connect")
    def _set_sqlite_pragma(dbapi_connection: Any, _connection_record: Any) -> None:
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        if not is_memory:
            cursor.execute("PRAGMA journal_mode=WAL")
        cursor.close()


def get_engine(database_url: str | None = None) -> Engine:
    """Return a cached SQLAlchemy Engine for database_url, preventing duplicate connections."""
    resolved_url = database_url or app.config.DATABASE_URL
    with _ENGINE_LOCK:
        if resolved_url in _ENGINES:
            return _ENGINES[resolved_url]

        try:
            parsed = make_url(resolved_url)
            is_sqlite = parsed.get_backend_name() == "sqlite"
            is_memory = is_sqlite and (not parsed.database or parsed.database == ":memory:")

            if is_sqlite:
                _ensure_sqlite_directory(resolved_url)

            connect_args = {"check_same_thread": False} if is_sqlite else {}
            engine = create_engine(
                resolved_url,
                connect_args=connect_args,
                pool_pre_ping=True,
                future=True,
            )

            if is_sqlite:
                _attach_sqlite_pragmas(engine, is_memory=is_memory)

            _ENGINES[resolved_url] = engine
            return engine
        except SQLAlchemyError as exc:
            raise DatabaseError(f"Failed to initialize database engine: {exc}") from exc


def get_session_factory(database_url: str | None = None) -> sessionmaker[Session]:
    """Return a cached sessionmaker bound to the engine for database_url."""
    resolved_url = database_url or app.config.DATABASE_URL
    with _ENGINE_LOCK:
        if resolved_url in _SESSION_FACTORIES:
            return _SESSION_FACTORIES[resolved_url]

    engine = get_engine(resolved_url)
    with _ENGINE_LOCK:
        if resolved_url not in _SESSION_FACTORIES:
            _SESSION_FACTORIES[resolved_url] = sessionmaker(
                bind=engine,
                autocommit=False,
                autoflush=False,
                expire_on_commit=False,
                class_=Session,
            )
        return _SESSION_FACTORIES[resolved_url]


def init_db(engine: Engine | None = None) -> None:
    """Create database tables idempotently."""
    # Ensure ORM models are registered on Base.metadata before create_all.
    import app.db.models  # noqa: F401

    target_engine = engine or get_engine()
    try:
        Base.metadata.create_all(bind=target_engine)
    except SQLAlchemyError as exc:
        raise DatabaseError(f"Failed to create database tables: {exc}") from exc


@contextmanager
def session_scope(
    session_factory: sessionmaker[Session] | None = None,
) -> Generator[Session, None, None]:
    """Transactional session context manager with automatic rollback and cleanup."""
    factory = session_factory or get_session_factory()
    session = factory()
    try:
        yield session
        session.commit()
    except DatabaseError:
        session.rollback()
        raise
    except SQLAlchemyError as exc:
        session.rollback()
        raise DatabaseError(f"Database transaction failed: {exc}") from exc
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def get_db() -> Generator[Session, None, None]:
    """FastAPI request-scoped database session dependency."""
    factory = get_session_factory()
    session = factory()
    try:
        yield session
    finally:
        session.close()


def dispose_engines() -> None:
    """Dispose all cached engines (useful on app shutdown or test teardown)."""
    with _ENGINE_LOCK:
        for engine in _ENGINES.values():
            engine.dispose()
        _ENGINES.clear()
        _SESSION_FACTORIES.clear()
