import logging
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api.v1.router import api_router
from app.core.config import settings
from app.core.exceptions import register_exception_handlers
from app.core.logging import setup_logging
from app.database.health import check_database_connection
from app.database.session import close_database_connection

setup_logging()

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None]:
    logger.info("Starting %s...", settings.APP_NAME)

    try:
        database_connected = await check_database_connection()

        if not database_connected:
            raise RuntimeError("Database connection failed")

        logger.info("Database connection established")

        yield

    finally:
        await close_database_connection()
        logger.info("Application shutdown complete")


app = FastAPI(
    title=settings.APP_NAME,
    version=settings.APP_VERSION,
    debug=settings.DEBUG,
    lifespan=lifespan,
)

register_exception_handlers(app)

app.include_router(
    api_router,
    prefix=settings.API_V1_PREFIX,
)


@app.get("/", tags=["Root"])
async def root() -> dict[str, str]:
    return {
        "success": "true",
        "message": settings.APP_NAME,
        "version": settings.APP_VERSION,
    }
