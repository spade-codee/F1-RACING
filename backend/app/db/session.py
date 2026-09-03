"""Database engine and session management."""

from __future__ import annotations

from contextlib import contextmanager
from typing import Iterator

from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from ..config import get_settings
from .models import Base

_settings = get_settings()

_connect_args: dict = {}
if _settings.database_url.startswith("sqlite"):
    # FastAPI serves requests from a thread pool, so a SQLite connection can
    # legitimately be used from a thread other than the one that created it.
    _connect_args["check_same_thread"] = False

engine: Engine = create_engine(
    _settings.database_url,
    echo=_settings.database_echo,
    future=True,
    pool_pre_ping=True,
    connect_args=_connect_args,
)


@event.listens_for(engine, "connect")
def _configure_sqlite(dbapi_connection, _record) -> None:
    """
    Turn on the SQLite settings the schema assumes.

    Foreign keys are OFF by default in SQLite, which would silently disable
    every ON DELETE CASCADE in the schema. WAL keeps reads from blocking while
    a simulation writes its results. Neither statement affects Postgres, where
    this listener never fires with a SQLite connection.
    """
    if not _settings.database_url.startswith("sqlite"):
        return
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.execute("PRAGMA journal_mode=WAL")
    cursor.close()


SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def init_db() -> None:
    """Create tables if they do not exist. Safe to call on every startup."""
    Base.metadata.create_all(bind=engine)


@contextmanager
def session_scope() -> Iterator[Session]:
    """Transactional scope: commit on success, roll back on failure."""
    session = SessionLocal()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def get_session() -> Iterator[Session]:
    """FastAPI dependency."""
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()
