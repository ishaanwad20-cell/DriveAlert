"""SQLAlchemy engine and session factory supporting SQLite and PostgreSQL."""

from pathlib import Path
from typing import Generator

from sqlalchemy import Engine, create_engine, event
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker
from sqlalchemy.pool import StaticPool

from src.backend.config import DatabaseConfig


class Base(DeclarativeBase):
    """Declarative base shared across all Module 9 ORM models."""


def create_db_engine(db_cfg: DatabaseConfig) -> Engine:
    """Create configured SQLAlchemy engine (enables SQLite foreign keys automatically)."""
    url = db_cfg.url
    kwargs = {"echo": db_cfg.echo, "pool_pre_ping": db_cfg.pool_pre_ping}

    if url.startswith("sqlite"):
        if url == "sqlite://" or ":memory:" in url:
            kwargs["connect_args"] = {"check_same_thread": False}
            kwargs["poolclass"] = StaticPool
        else:
            raw_path = url.split("sqlite:///")[-1]
            if raw_path:
                Path(raw_path).parent.mkdir(parents=True, exist_ok=True)
            kwargs["connect_args"] = {"check_same_thread": False}

    engine = create_engine(url, **kwargs)

    if url.startswith("sqlite"):
        @event.listens_for(engine, "connect")
        def _enable_sqlite_fk(dbapi_connection, _connection_record) -> None:
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()

    return engine


def create_session_factory(engine: Engine) -> sessionmaker[Session]:
    """Create a SQLAlchemy sessionmaker bound to the active engine."""
    return sessionmaker(autocommit=False, autoflush=False, bind=engine, expire_on_commit=False)


def session_scope(factory: sessionmaker[Session]) -> Generator[Session, None, None]:
    """Yield a transactional SQLAlchemy Session."""
    db = factory()
    try:
        yield db
    finally:
        db.close()
