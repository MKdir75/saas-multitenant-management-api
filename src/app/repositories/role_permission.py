from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.membership import Membership
from app.models.permission import Permission
from app.models.role import Role
from app.models.role_permission import RolePermission


class RolePermissionRepository:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def get_role_permissions(
        self,
        role_id: UUID,
    ) -> list[Permission]:
        result = await self.db.execute(
            select(Permission)
            .join(
                RolePermission,
                RolePermission.permission_id == Permission.id,
            )
            .where(RolePermission.role_id == role_id)
            .order_by(Permission.resource, Permission.action)
        )
        return list(result.scalars().all())

    async def get_user_permissions(
        self,
        user_id: UUID,
        organization_id: UUID,
    ) -> list[str]:
        statement = (
            select(Permission.name)
            .select_from(Membership)
            .join(
                Role,
                Role.id == Membership.role_id,
            )
            .join(
                RolePermission,
                RolePermission.role_id == Role.id,
            )
            .join(
                Permission,
                Permission.id == RolePermission.permission_id,
            )
            .where(
                Membership.user_id == user_id,
                Membership.organization_id == organization_id,
                Membership.is_active.is_(True),
                Role.organization_id == organization_id,
                Role.is_active.is_(True),
            )
            .order_by(Permission.name)
        )

        result = await self.db.execute(statement)

        return list(result.scalars().all())

    async def permission_exists(
        self,
        role_id: UUID,
        permission_id: UUID,
    ) -> bool:
        result = await self.db.execute(
            select(RolePermission).where(
                RolePermission.role_id == role_id,
                RolePermission.permission_id == permission_id,
            )
        )
        return result.scalar_one_or_none() is not None

    async def assign_permission(
        self,
        role_id: UUID,
        permission_id: UUID,
    ) -> RolePermission:
        role_permission = RolePermission(
            role_id=role_id,
            permission_id=permission_id,
        )

        self.db.add(role_permission)
        await self.db.flush()
        await self.db.refresh(role_permission)

        return role_permission

    async def remove_permission(
        self,
        role_id: UUID,
        permission_id: UUID,
    ) -> bool:
        result = await self.db.execute(
            select(RolePermission).where(
                RolePermission.role_id == role_id,
                RolePermission.permission_id == permission_id,
            )
        )
        role_permission = result.scalar_one_or_none()

        if role_permission is None:
            return False

        await self.db.delete(role_permission)
        await self.db.flush()

        return True
