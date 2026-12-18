from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.permission import Permission
from app.repositories.base import BaseRepository


class PermissionRepository(BaseRepository[Permission]):
    def __init__(self, db: AsyncSession) -> None:
        super().__init__(Permission, db)

    async def get_by_name(
        self,
        name: str,
    ) -> Permission | None:
        result = await self.db.execute(
            select(Permission).where(
                Permission.name == name
            )
        )
        return result.scalar_one_or_none()

    async def get_by_resource_and_action(
        self,
        resource: str,
        action: str,
    ) -> Permission | None:
        result = await self.db.execute(
            select(Permission).where(
                Permission.resource == resource,
                Permission.action == action,
            )
        )
        return result.scalar_one_or_none()

    async def get_all_permissions(
        self,
        offset: int = 0,
        limit: int = 100,
    ) -> list[Permission]:
        result = await self.db.execute(
            select(Permission)
            .order_by(Permission.resource, Permission.action)
            .offset(offset)
            .limit(limit)
        )
        return list(result.scalars().all())
