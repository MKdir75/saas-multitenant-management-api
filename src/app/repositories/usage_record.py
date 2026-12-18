from datetime import datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.usage_record import UsageRecord
from app.repositories.base import BaseRepository


class UsageRecordRepository(BaseRepository[UsageRecord]):
    def __init__(self, db: AsyncSession) -> None:
        super().__init__(UsageRecord, db)

    async def get_usage_record(
        self,
        organization_id: UUID,
        metric: str,
        period_start: datetime,
        period_end: datetime,
    ) -> UsageRecord | None:
        result = await self.db.execute(
            select(UsageRecord).where(
                UsageRecord.organization_id == organization_id,
                UsageRecord.metric == metric,
                UsageRecord.period_start == period_start,
                UsageRecord.period_end == period_end,
            )
        )
        return result.scalar_one_or_none()

    async def get_organization_usage(
        self,
        organization_id: UUID,
        offset: int = 0,
        limit: int = 100,
    ) -> list[UsageRecord]:
        result = await self.db.execute(
            select(UsageRecord)
            .where(
                UsageRecord.organization_id == organization_id
            )
            .order_by(UsageRecord.period_start.desc())
            .offset(offset)
            .limit(limit)
        )
        return list(result.scalars().all())

    async def get_usage_by_metric(
        self,
        organization_id: UUID,
        metric: str,
        offset: int = 0,
        limit: int = 100,
    ) -> list[UsageRecord]:
        result = await self.db.execute(
            select(UsageRecord)
            .where(
                UsageRecord.organization_id == organization_id,
                UsageRecord.metric == metric,
            )
            .order_by(UsageRecord.period_start.desc())
            .offset(offset)
            .limit(limit)
        )
        return list(result.scalars().all())
