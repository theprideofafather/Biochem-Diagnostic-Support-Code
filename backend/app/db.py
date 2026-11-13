"""Database engine and sessions. Synchronous SQLAlchemy with psycopg 3 (D-007)."""

from functools import lru_cache

from sqlalchemy import Engine, create_engine, text
from sqlalchemy.orm import Session, sessionmaker

from app.config import get_settings


@lru_cache
def get_engine() -> Engine:
    settings = get_settings()
    if not settings.database_url:
        raise RuntimeError("DATABASE_URL is not set; copy .env.example to .env")
    return create_engine(
        settings.database_url, pool_pre_ping=True, connect_args={"connect_timeout": settings.db_connect_timeout_seconds}
    )


def new_session() -> Session:
    return sessionmaker(get_engine(), expire_on_commit=False)()


def database_ok() -> bool:
    """True if the database answers a trivial query. Used by the health check."""
    try:
        with get_engine().connect() as connection:
            connection.execute(text("SELECT 1"))
        return True
    except Exception:  # any failure means "not reachable"; the reason is not shown to clients
        return False
