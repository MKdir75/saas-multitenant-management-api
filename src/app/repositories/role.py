from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.role import Role
from app.repositories.base import BaseRepository


class RoleRepository(BaseRepository[Role]):
    def __init__(self, db: AsyncSession) -> None:
        super().__init__(Role, db)

    async def get_by_name(
        self,
        name: str,
        organization_id: UUID,
    ) -> Role | None:
        result = await self.db.execute(
            select(Role).where(
                Role.name == name,
                Role.organization_id == organization_id,
            )
        )
        return result.scalar_one_or_none()

    async def get_global_role(
        self,
        name: str,
    ) -> Role | None:
        result = await self.db.execute(
            select(Role).where(
                Role.name == name,
                Role.organization_id.is_(None),
            )
        )
        return result.scalar_one_or_none()

    async def get_organization_roles(
        self,
        organization_id: UUID,
        offset: int = 0,
        limit: int = 20,
    ) -> list[Role]:
        result = await self.db.execute(
            select(Role)
            .where(Role.organization_id == organization_id)
            .order_by(Role.created_at.desc())
            .offset(offset)
            .limit(limit)
        )
        return list(result.scalars().all())

    async def get_active_roles(
        self,
        organization_id: UUID,
    ) -> list[Role]:
        result = await self.db.execute(
            select(Role).where(
                Role.organization_id == organization_id,
                Role.is_active.is_(True),
            )
        )
        return list(result.scalars().all())
