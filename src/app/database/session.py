from collections.abc import AsyncGenerator

from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.core.config import settings

# ==========================================
# ASYNC DATABASE ENGINE
# ==========================================

engine = create_async_engine(
    settings.DATABASE_URL,
    echo=settings.DEBUG,
    pool_pre_ping=True,
)


# ==========================================
# ASYNC SESSION FACTORY
# ==========================================

AsyncSessionLocal = async_sessionmaker(
    bind=engine,
    class_=AsyncSession,
    expire_on_commit=False,
    autoflush=False,
)


# ==========================================
# DATABASE DEPENDENCY
# ==========================================

async def get_db() -> AsyncGenerator[AsyncSession]:
    async with AsyncSessionLocal() as session:
        try:
            yield session

        except Exception:
            await session.rollback()
            raise


# ==========================================
# DATABASE SHUTDOWN
# ==========================================

async def close_database_connection() -> None:
    await engine.dispose()
