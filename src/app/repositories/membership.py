from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.membership import Membership
from app.models.role import Role
from app.repositories.base import BaseRepository


class MembershipRepository(BaseRepository[Membership]):
    def __init__(self, db: AsyncSession) -> None:
        super().__init__(Membership, db)

    async def get_by_user_and_organization(
        self,
        user_id: UUID,
        organization_id: UUID,
    ) -> Membership | None:
        result = await self.db.execute(
            select(Membership).where(
                Membership.user_id == user_id,
                Membership.organization_id == organization_id,
            )
        )
        return result.scalar_one_or_none()

    async def get_by_id_and_organization(
        self,
        membership_id: UUID,
        organization_id: UUID,
    ) -> Membership | None:
        result = await self.db.execute(
            select(Membership).where(
                Membership.id == membership_id,
                Membership.organization_id == organization_id,
            )
        )
        return result.scalar_one_or_none()

    async def get_user_memberships(
        self,
        user_id: UUID,
        offset: int = 0,
        limit: int = 20,
    ) -> list[Membership]:
        result = await self.db.execute(
            select(Membership)
            .options(
                selectinload(Membership.organization),
                selectinload(Membership.role),
            )
            .where(Membership.user_id == user_id)
            .order_by(Membership.joined_at.desc())
            .offset(offset)
            .limit(limit)
        )
        return list(result.scalars().all())

    async def get_organization_members(
        self,
        organization_id: UUID,
        offset: int = 0,
        limit: int = 20,
    ) -> list[Membership]:
        result = await self.db.execute(
            select(Membership)
            .options(
                selectinload(Membership.user),
                selectinload(Membership.role),
            )
            .where(
                Membership.organization_id == organization_id
            )
            .order_by(Membership.joined_at.desc())
            .offset(offset)
            .limit(limit)
        )
        return list(result.scalars().all())

    async def get_active_organization_members(
        self,
        organization_id: UUID,
        offset: int = 0,
        limit: int = 20,
    ) -> list[Membership]:
        result = await self.db.execute(
            select(Membership)
            .options(
                selectinload(Membership.user),
                selectinload(Membership.role),
            )
            .where(
                Membership.organization_id == organization_id,
                Membership.is_active.is_(True),
            )
            .order_by(Membership.joined_at.desc())
            .offset(offset)
            .limit(limit)
        )
        return list(result.scalars().all())

    async def get_active_membership(
        self,
        user_id: UUID,
        organization_id: UUID,
    ) -> Membership | None:
        result = await self.db.execute(
            select(Membership).where(
                Membership.user_id == user_id,
                Membership.organization_id == organization_id,
                Membership.is_active.is_(True),
            )
        )
        return result.scalar_one_or_none()

    async def get_active_membership_with_role(
        self,
        user_id: UUID,
        organization_id: UUID,
    ) -> Membership | None:
        result = await self.db.execute(
            select(Membership)
            .options(selectinload(Membership.role))
            .join(Role, Membership.role_id == Role.id)
            .where(
                Membership.user_id == user_id,
                Membership.organization_id == organization_id,
                Membership.is_active.is_(True),
                Role.organization_id == organization_id,
                Role.is_active.is_(True),
            )
        )
        return result.scalar_one_or_none()

    async def count_active_organization_admins(
        self,
        organization_id: UUID,
    ) -> int:
        result = await self.db.execute(
            select(func.count(Membership.id))
            .join(Role, Membership.role_id == Role.id)
            .where(
                Membership.organization_id == organization_id,
                Membership.is_active.is_(True),
                Role.organization_id == organization_id,
                Role.name == "ORGANIZATION_ADMIN",
                Role.is_active.is_(True),
            )
        )
        return result.scalar_one()
