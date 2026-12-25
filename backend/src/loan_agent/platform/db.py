"""Async SQLAlchemy engine and session factory construction."""

from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker, create_async_engine

from loan_agent.adapters.postgres.sessions import Sessions


def build_engine(url: str) -> AsyncEngine:
    """Pooled connections are pinged before use, so a database restart costs only the requests
    in flight when it happened; the stale connections are replaced on their next checkout."""
    return create_async_engine(url, pool_pre_ping=True)


def session_factory(engine: AsyncEngine) -> Sessions:
    return Sessions(async_sessionmaker(engine, expire_on_commit=False))
