from uuid import UUID

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import (
    PermissionDeniedException,
    ResourceConflictException,
    ResourceNotFoundException,
    TenantIsolationException,
)
from app.models.role import Role
from app.models.user import User
from app.repositories.membership import MembershipRepository
from app.repositories.organization import OrganizationRepository
from app.repositories.permission import PermissionRepository
from app.repositories.role import RoleRepository
from app.repositories.role_permission import RolePermissionRepository
from app.schemas.role_permission import (
    RolePermissionResponse,
    RolePermissionsResponse,
)


class RolePermissionService:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db
        self.organization_repository = OrganizationRepository(db)
        self.membership_repository = MembershipRepository(db)
        self.role_repository = RoleRepository(db)
        self.permission_repository = PermissionRepository(db)
        self.role_permission_repository = RolePermissionRepository(db)

    async def _require_organization_admin(
        self,
        current_user: User,
        organization_id: UUID,
    ) -> None:
        organization = await self.organization_repository.get_by_id(
            organization_id
        )

        if organization is None:
            raise ResourceNotFoundException("Organization not found")

        if not organization.is_active:
            raise PermissionDeniedException("Organization is inactive")

        if current_user.is_super_admin:
            return

        membership = (
            await self.membership_repository.get_active_membership_with_role(
                user_id=current_user.id,
                organization_id=organization_id,
            )
        )

        if membership is None:
            raise TenantIsolationException(
                "You are not an active member of this organization"
            )

        role = membership.role

        if not (
            role.is_system_role
            and role.name == "ORGANIZATION_ADMIN"
        ):
            raise PermissionDeniedException(
                "Organization admin permission required"
            )

    async def _get_organization_role(
        self,
        organization_id: UUID,
        role_id: UUID,
    ) -> Role:
        role = await self.role_repository.get_by_id(role_id)

        if role is None:
            raise ResourceNotFoundException("Role not found")

        if role.organization_id != organization_id:
            raise TenantIsolationException(
                "Role does not belong to this organization"
            )

        if not role.is_active:
            raise PermissionDeniedException("Role is inactive")

        return role

    async def assign_permission(
        self,
        current_user: User,
        organization_id: UUID,
        role_id: UUID,
        permission_id: UUID,
    ) -> RolePermissionResponse:
        try:
            organization = (
                await self.organization_repository.get_by_id_for_update(
                    organization_id
                )
            )

            if organization is None:
                raise ResourceNotFoundException("Organization not found")

            if not organization.is_active:
                raise PermissionDeniedException("Organization is inactive")

            await self._require_organization_admin(
                current_user=current_user,
                organization_id=organization_id,
            )

            await self._get_organization_role(
                organization_id=organization_id,
                role_id=role_id,
            )

            permission = await self.permission_repository.get_by_id(
                permission_id
            )

            if permission is None:
                raise ResourceNotFoundException("Permission not found")

            if await self.role_permission_repository.permission_exists(
                role_id=role_id,
                permission_id=permission_id,
            ):
                raise ResourceConflictException(
                    "Permission is already assigned to this role"
                )

            assignment = (
                await self.role_permission_repository.assign_permission(
                    role_id=role_id,
                    permission_id=permission_id,
                )
            )

            await self.db.commit()

            return RolePermissionResponse.model_validate(assignment)

        except IntegrityError as exc:
            await self.db.rollback()
            raise ResourceConflictException(
                "Permission assignment conflicts with an existing record"
            ) from exc

        except Exception:
            await self.db.rollback()
            raise

    async def get_role_permissions(
        self,
        current_user: User,
        organization_id: UUID,
        role_id: UUID,
    ) -> RolePermissionsResponse:
        await self._require_organization_admin(
            current_user=current_user,
            organization_id=organization_id,
        )

        role = await self._get_organization_role(
            organization_id=organization_id,
            role_id=role_id,
        )

        permissions = (
            await self.role_permission_repository.get_role_permissions(
                role_id=role.id
            )
        )

        return RolePermissionsResponse(
            role_id=role.id,
            permissions=permissions,
        )

    async def remove_permission(
        self,
        current_user: User,
        organization_id: UUID,
        role_id: UUID,
        permission_id: UUID,
    ) -> None:
        try:
            organization = (
                await self.organization_repository.get_by_id_for_update(
                    organization_id
                )
            )

            if organization is None:
                raise ResourceNotFoundException("Organization not found")

            if not organization.is_active:
                raise PermissionDeniedException("Organization is inactive")

            await self._require_organization_admin(
                current_user=current_user,
                organization_id=organization_id,
            )

            await self._get_organization_role(
                organization_id=organization_id,
                role_id=role_id,
            )

            removed = await self.role_permission_repository.remove_permission(
                role_id=role_id,
                permission_id=permission_id,
            )

            if not removed:
                raise ResourceNotFoundException(
                    "Permission assignment not found"
                )

            await self.db.commit()

        except Exception:
            await self.db.rollback()
            raise
