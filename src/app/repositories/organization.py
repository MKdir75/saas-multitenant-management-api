from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.organization import Organization
from app.repositories.base import BaseRepository


class OrganizationRepository(BaseRepository[Organization]):
    def __init__(self, db: AsyncSession) -> None:
        super().__init__(Organization, db)

    async def get_by_slug(
        self,
        slug: str,
    ) -> Organization | None:
        result = await self.db.execute(
            select(Organization).where(
                Organization.slug == slug
            )
        )
        return result.scalar_one_or_none()

    async def slug_exists(
        self,
        slug: str,
    ) -> bool:
        result = await self.db.execute(
            select(Organization.id).where(
                Organization.slug == slug
            )
        )
        return result.scalar_one_or_none() is not None

    async def get_active_organizations(
        self,
        offset: int = 0,
        limit: int = 20,
    ) -> list[Organization]:
        result = await self.db.execute(
            select(Organization)
            .where(Organization.is_active.is_(True))
            .order_by(Organization.created_at.desc())
            .offset(offset)
            .limit(limit)
        )
        return list(result.scalars().all())

    async def get_by_id_for_update(
        self,
        organization_id: UUID,
    ) -> Organization | None:
        result = await self.db.execute(
            select(Organization)
            .where(Organization.id == organization_id)
            .with_for_update()
        )
        return result.scalar_one_or_none()
