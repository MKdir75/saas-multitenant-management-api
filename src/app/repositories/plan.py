from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.plan import Plan
from app.repositories.base import BaseRepository


class PlanRepository(BaseRepository[Plan]):
    def __init__(self, db: AsyncSession) -> None:
        super().__init__(Plan, db)

    async def get_by_code(
        self,
        code: str,
    ) -> Plan | None:
        result = await self.db.execute(
            select(Plan).where(Plan.code == code)
        )
        return result.scalar_one_or_none()

    async def get_by_name(
        self,
        name: str,
    ) -> Plan | None:
        result = await self.db.execute(
            select(Plan).where(Plan.name == name)
        )
        return result.scalar_one_or_none()

    async def get_active_plans(
        self,
        offset: int = 0,
        limit: int = 20,
    ) -> list[Plan]:
        result = await self.db.execute(
            select(Plan)
            .where(Plan.is_active.is_(True))
            .order_by(Plan.price.asc())
            .offset(offset)
            .limit(limit)
        )
        return list(result.scalars().all())

    async def code_exists(
        self,
        code: str,
    ) -> bool:
        result = await self.db.execute(
            select(Plan.id).where(Plan.code == code)
        )
        return result.scalar_one_or_none() is not None
