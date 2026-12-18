from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.constants import DEFAULT_PAGE_SIZE, MAX_PAGE_SIZE
from app.core.exceptions import (
    PermissionDeniedException,
    ResourceConflictException,
)
from app.models.permission import Permission
from app.models.user import User
from app.repositories.permission import PermissionRepository
from app.schemas.permission import PermissionCreate


class PermissionService:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db
        self.permission_repository = PermissionRepository(db)

    @staticmethod
    def _validate_pagination(
        offset: int,
        limit: int,
    ) -> None:
        if offset < 0:
            raise ValueError("Offset cannot be negative")

        if limit < 1 or limit > MAX_PAGE_SIZE:
            raise ValueError(
                f"Limit must be between 1 and {MAX_PAGE_SIZE}"
            )

    @staticmethod
    def _require_super_admin(current_user: User) -> None:
        if not current_user.is_super_admin:
            raise PermissionDeniedException(
                "Super Admin access required"
            )

    async def create_permission(
        self,
        current_user: User,
        permission_data: PermissionCreate,
    ) -> Permission:
        self._require_super_admin(current_user)

        try:
            name = permission_data.name.strip().lower()
            resource = permission_data.resource.strip().lower()
            action = permission_data.action.strip().lower()

            existing_permission = (
                await self.permission_repository.get_by_name(name)
            )

            if existing_permission is not None:
                raise ResourceConflictException(
                    "Permission name already exists"
                )

            existing_pair = (
                await self.permission_repository.get_by_resource_and_action(
                    resource=resource,
                    action=action,
                )
            )

            if existing_pair is not None:
                raise ResourceConflictException(
                    "Permission already exists for this resource and action"
                )

            permission = await self.permission_repository.create(
                {
                    "name": name,
                    "resource": resource,
                    "action": action,
                    "description": permission_data.description,
                    "is_system_permission": True,
                }
            )

            await self.db.commit()
            return permission

        except IntegrityError as exc:
            await self.db.rollback()
            raise ResourceConflictException(
                "Permission could not be created because of a conflict"
            ) from exc

        except Exception:
            await self.db.rollback()
            raise

    async def get_all_permissions(
        self,
        current_user: User,
        offset: int = 0,
        limit: int = DEFAULT_PAGE_SIZE,
    ) -> list[Permission]:
        self._require_super_admin(current_user)
        self._validate_pagination(offset, limit)

        return await self.permission_repository.get_all_permissions(
            offset=offset,
            limit=limit,
        )
