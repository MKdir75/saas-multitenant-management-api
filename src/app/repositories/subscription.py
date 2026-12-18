from datetime import datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.subscription import Subscription
from app.repositories.base import BaseRepository


class SubscriptionRepository(BaseRepository[Subscription]):
    CURRENT_STATUSES = ("trialing", "active", "past_due")

    def __init__(self, db: AsyncSession) -> None:
        super().__init__(Subscription, db)

    async def get_current_subscription(
        self,
        organization_id: UUID,
    ) -> Subscription | None:
        result = await self.db.execute(
            select(Subscription).where(
                Subscription.organization_id == organization_id,
                Subscription.status.in_(self.CURRENT_STATUSES),
            )
        )
        return result.scalar_one_or_none()

    async def get_organization_subscriptions(
        self,
        organization_id: UUID,
        offset: int = 0,
        limit: int = 20,
    ) -> list[Subscription]:
        result = await self.db.execute(
            select(Subscription)
            .where(
                Subscription.organization_id == organization_id
            )
            .order_by(Subscription.created_at.desc())
            .offset(offset)
            .limit(limit)
        )
        return list(result.scalars().all())

    async def get_expiring_subscriptions(
        self,
        before: datetime,
        offset: int = 0,
        limit: int = 100,
    ) -> list[Subscription]:
        result = await self.db.execute(
            select(Subscription)
            .where(
                Subscription.status.in_(self.CURRENT_STATUSES),
                Subscription.current_period_end <= before,
            )
            .order_by(Subscription.current_period_end.asc())
            .offset(offset)
            .limit(limit)
        )
        return list(result.scalars().all())

    async def get_subscriptions_by_status(
        self,
        status: str,
        offset: int = 0,
        limit: int = 20,
    ) -> list[Subscription]:
        result = await self.db.execute(
            select(Subscription)
            .where(Subscription.status == status)
            .order_by(Subscription.created_at.desc())
            .offset(offset)
            .limit(limit)
        )
        return list(result.scalars().all())
