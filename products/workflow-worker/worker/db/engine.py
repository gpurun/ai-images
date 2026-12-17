from __future__ import annotations

from pathlib import Path

from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine

from worker.db.models import Base

_engines: dict[str, AsyncEngine] = {}
_session_factories: dict[str, async_sessionmaker[AsyncSession]] = {}


def _normalize_sqlite_url(url: str) -> str:
    if url.startswith("sqlite+aiosqlite://"):
        return url
    if url.startswith("sqlite:///"):
        return "sqlite+aiosqlite:///" + url[len("sqlite:///") :]
    if url.startswith("sqlite://"):
        return "sqlite+aiosqlite://" + url[len("sqlite://") :]
    return url


def get_engine(database_url: str) -> AsyncEngine:
    url = _normalize_sqlite_url(database_url)
    engine = _engines.get(url)
    if engine is None:
        if url.startswith("sqlite+aiosqlite:///"):
            db_path = url[len("sqlite+aiosqlite:///") :]
            if db_path and db_path != ":memory:":
                Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        engine = create_async_engine(url, future=True)
        _engines[url] = engine
    return engine


def get_session_factory(database_url: str) -> async_sessionmaker[AsyncSession]:
    url = _normalize_sqlite_url(database_url)
    factory = _session_factories.get(url)
    if factory is None:
        factory = async_sessionmaker(get_engine(url), expire_on_commit=False)
        _session_factories[url] = factory
    return factory


async def init_db(database_url: str) -> None:
    engine = get_engine(database_url)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
