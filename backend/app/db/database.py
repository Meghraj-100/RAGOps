"""SQLAlchemy async engine, configurable connection pool, and session factory."""

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    pass


_engine = None
_async_session = None


def get_engine():
    """Lazy engine creation with pool sizing and liveness settings from central config."""
    global _engine
    if _engine is None:
        from app.core.config import get_settings

        settings = get_settings()
        db_url = settings.database_url.strip().strip("'\"")
        # Use asyncpg for non-blocking database I/O on the FastAPI event loop.
        engine_kwargs: dict = {
            "echo": False,
            "pool_pre_ping": settings.db_pool_pre_ping,
        }
        if not db_url.startswith("sqlite"):
            engine_kwargs.update(
                {
                    "pool_size": settings.db_pool_size,
                    "max_overflow": settings.db_max_overflow,
                    "pool_timeout": settings.db_pool_timeout,
                    "pool_recycle": settings.db_pool_recycle,
                }
            )
        _engine = create_async_engine(db_url, **engine_kwargs)
    return _engine


def get_session_factory():
    global _async_session
    if _async_session is None:
        _async_session = async_sessionmaker(
            get_engine(), class_=AsyncSession, expire_on_commit=False
        )
    return _async_session


async def check_db_ready() -> bool:
    """Execute a lightweight connectivity probe against PostgreSQL."""
    eng = get_engine()
    async with eng.connect() as conn:
        await conn.execute(text("SELECT 1"))
    return True


async def close_engine() -> None:
    """Dispose the engine and reset module singletons on shutdown."""
    global _engine, _async_session
    if _engine is not None:
        await _engine.dispose()
        _engine = None
        _async_session = None


def __getattr__(name: str):
    if name == "engine":
        return get_engine()
    raise AttributeError(f"module '{__name__}' has no attribute '{name}'")


async def get_db() -> AsyncSession:
    """Dependency that yields a transactional database session."""
    session_factory = get_session_factory()
    async with session_factory() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
