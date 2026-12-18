from __future__ import annotations

from collections.abc import Generator
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from backend.db.config import DatabaseSettings


def create_db_engine(settings: DatabaseSettings | None = None):
    cfg = settings or DatabaseSettings.from_env()
    return create_engine(cfg.database_url, echo=cfg.echo, future=True)


def create_session_factory(engine=None) -> sessionmaker[Session]:
    eng = engine or create_db_engine()
    return sessionmaker(bind=eng, autoflush=False, autocommit=False, expire_on_commit=False)


def get_db_session(session_factory: sessionmaker[Session]) -> Generator[Session, None, None]:
    session = session_factory()
    try:
        yield session
    finally:
        session.close()
