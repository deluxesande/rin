import os

from sqlalchemy import Connection, Engine, create_engine

engine: Engine | None = None


def db_url(url: str | None = None) -> str:
    # Fail fast on missing config: DATABASE_URL comes from .env (uv run --env-file .env)
    # SQLAlchemy needs the driver named; psycopg 3 is "postgresql+psycopg"
    return (url or os.environ["DATABASE_URL"]).replace("postgresql://", "postgresql+psycopg://", 1)


def open_db(url: str | None = None) -> None:
    # Each process opens its own engine (pools must not cross a fork)
    # pre_ping drops connections the server closed, so a DB restart doesn't fail the next request
    global engine
    engine = create_engine(db_url(url), pool_size=10, max_overflow=10, pool_pre_ping=True)


def close_db() -> None:
    if engine:
        engine.dispose()


def connection():
    # One transaction: commits when the block ends, rolls back on error
    if engine is None:
        raise RuntimeError("Call open_db() first")
    return engine.begin()


__all__ = ["Connection", "close_db", "connection", "db_url", "open_db"]
