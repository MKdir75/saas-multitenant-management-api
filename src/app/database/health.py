from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.database.session import engine

# ==========================================
# DATABASE HEALTH CHECK
# ==========================================

async def check_database_connection() -> bool:
    """
    Check whether PostgreSQL is reachable.

    Returns:
        True: Database connection is healthy.
        False: Database connection failed.
    """

    try:
        async with engine.connect() as connection:
            await connection.execute(text("SELECT 1"))

        return True

    except SQLAlchemyError:
        return False
