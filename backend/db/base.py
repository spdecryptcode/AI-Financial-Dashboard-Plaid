from __future__ import annotations

from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker
from sqlalchemy import create_engine

from config import get_settings


class Base(DeclarativeBase):
    pass


def _build_sync_url(async_url: str) -> str:
    """Convert asyncpg URL to psycopg2-compatible sync URL."""
    return async_url.replace("postgresql+asyncpg://", "postgresql+psycopg2://", 1)


# ── Async engine (used by FastAPI route handlers) ─────────────────────────────
_settings = get_settings()

async_engine = create_async_engine(
    _settings.database_url,
    echo=False,
    pool_size=10,
    max_overflow=20,
    pool_pre_ping=True,
)

AsyncSessionLocal: async_sessionmaker[AsyncSession] = async_sessionmaker(
    bind=async_engine,
    expire_on_commit=False,
    autocommit=False,
    autoflush=False,
)

# ── Sync engine (used by APScheduler workers + Alembic migrations) ────────────
sync_engine = create_engine(
    _build_sync_url(_settings.database_url),
    echo=False,
    pool_size=5,
    max_overflow=10,
    pool_pre_ping=True,
)

SyncSessionLocal = sessionmaker(bind=sync_engine, autocommit=False, autoflush=False)


# ── FastAPI dependency (yield-based, used with Depends()) ─────────────────────
async def get_async_session() -> AsyncGenerator[AsyncSession, None]:
    async with AsyncSessionLocal() as session:
        yield session


# ── Async context manager (used outside FastAPI: analytics, ingestion, agents) ─
@asynccontextmanager
async def get_db_session() -> AsyncGenerator[AsyncSession, None]:
    async with AsyncSessionLocal() as session:
        yield session
