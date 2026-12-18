from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.constants import DEFAULT_PAGE_SIZE, MAX_PAGE_SIZE
from app.core.exceptions import (
    PermissionDeniedException,
    ResourceNotFoundException,
    TenantIsolationException,
)
from app.models.membership import Membership
from app.models.user import User
from app.repositories.membership import MembershipRepository
from app.repositories.organization import OrganizationRepository
from app.repositories.role import RoleRepository
from app.services.audit_log import AuditLogService


class MembershipService:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db
        self.membership_repository = MembershipRepository(db)
        self.organization_repository = OrganizationRepository(db)
        self.role_repository = RoleRepository(db)
        self.audit_log_service = AuditLogService(db)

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

    async def get_my_memberships(
        self,
        current_user: User,
        offset: int = 0,
        limit: int = DEFAULT_PAGE_SIZE,
    ) -> list[Membership]:
        self._validate_pagination(offset, limit)

        return await self.membership_repository.get_user_memberships(
            user_id=current_user.id,
            offset=offset,
            limit=limit,
        )

    async def _get_active_organization(
        self,
        organization_id: UUID,
    ):
        organization = await self.organization_repository.get_by_id(
            organization_id
        )

        if organization is None:
            raise ResourceNotFoundException(
                "Organization not found"
            )

        if not organization.is_active:
            raise PermissionDeniedException(
                "Organization is inactive"
            )

        return organization

    async def _require_organization_admin(
        self,
        user_id: UUID,
        organization_id: UUID,
    ) -> Membership:
        membership = (
            await self.membership_repository.get_active_membership_with_role(
                user_id=user_id,
                organization_id=organization_id,
            )
        )

        if membership is None:
            raise TenantIsolationException(
                "You are not an active member of this organization"
            )

        if membership.role.name != "ORGANIZATION_ADMIN":
            raise PermissionDeniedException(
                "Organization admin permission required"
            )

        return membership

    async def get_organization_members(
        self,
        current_user: User,
        organization_id: UUID,
        offset: int = 0,
        limit: int = DEFAULT_PAGE_SIZE,
    ) -> list[Membership]:
        self._validate_pagination(offset, limit)

        await self._get_active_organization(organization_id)

        await self._require_organization_admin(
            user_id=current_user.id,
            organization_id=organization_id,
        )

        return await self.membership_repository.get_organization_members(
            organization_id=organization_id,
            offset=offset,
            limit=limit,
        )

    async def update_member_role(
        self,
        current_user: User,
        organization_id: UUID,
        membership_id: UUID,
        new_role_id: UUID,
    ) -> Membership:
        try:
            organization = (
                await self.organization_repository.get_by_id_for_update(
                    organization_id
                )
            )

            if organization is None:
                raise ResourceNotFoundException(
                    "Organization not found"
                )

            if not organization.is_active:
                raise PermissionDeniedException(
                    "Organization is inactive"
                )

            await self._require_organization_admin(
                user_id=current_user.id,
                organization_id=organization_id,
            )

            target_membership = (
                await self.membership_repository.get_by_id_and_organization(
                    membership_id=membership_id,
                    organization_id=organization_id,
                )
            )

            if target_membership is None:
                raise ResourceNotFoundException(
                    "Membership not found"
                )

            if not target_membership.is_active:
                raise PermissionDeniedException(
                    "Cannot update an inactive membership"
                )

            if target_membership.user_id == current_user.id:
                raise PermissionDeniedException(
                    "You cannot change your own role"
                )

            new_role = await self.role_repository.get_by_id(
                new_role_id
            )

            if new_role is None:
                raise ResourceNotFoundException(
                    "Role not found"
                )

            if new_role.organization_id != organization_id:
                raise TenantIsolationException(
                    "Role does not belong to this organization"
                )

            if not new_role.is_active:
                raise PermissionDeniedException(
                    "Cannot assign an inactive role"
                )

            current_role = await self.role_repository.get_by_id(
                target_membership.role_id
            )

            if current_role is None:
                raise ResourceNotFoundException(
                    "Current membership role not found"
                )

            is_admin_demotion = (
                current_role.name == "ORGANIZATION_ADMIN"
                and new_role.name != "ORGANIZATION_ADMIN"
            )

            if is_admin_demotion:
                admin_count = (
                    await self.membership_repository.count_active_organization_admins(
                        organization_id
                    )
                )

                if admin_count <= 1:
                    raise PermissionDeniedException(
                        "Cannot demote the last active organization admin"
                    )

            updated_membership = (
                await self.membership_repository.update(
                    target_membership,
                    {"role_id": new_role_id},
                )
            )

            await self.audit_log_service.record_event(
                actor_id=current_user.id,
                organization_id=organization_id,
                action="membership.role_updated",
                resource_type="membership",
                resource_id=str(membership_id),
                details={
                    "user_id": str(target_membership.user_id),
                    "old_role": current_role.name,
                    "new_role": new_role.name,
                },
            )

            await self.db.commit()

            return updated_membership

        except Exception:
            await self.db.rollback()
            raise

    async def deactivate_member(
        self,
        current_user: User,
        organization_id: UUID,
        membership_id: UUID,
    ) -> Membership:
        try:
            organization = (
                await self.organization_repository.get_by_id_for_update(
                    organization_id
                )
            )

            if organization is None:
                raise ResourceNotFoundException(
                    "Organization not found"
                )

            if not organization.is_active:
                raise PermissionDeniedException(
                    "Organization is inactive"
                )

            await self._require_organization_admin(
                user_id=current_user.id,
                organization_id=organization_id,
            )

            target_membership = (
                await self.membership_repository.get_by_id_and_organization(
                    membership_id=membership_id,
                    organization_id=organization_id,
                )
            )

            if target_membership is None:
                raise ResourceNotFoundException(
                    "Membership not found"
                )

            if not target_membership.is_active:
                raise PermissionDeniedException(
                    "Membership is already inactive"
                )

            if target_membership.user_id == current_user.id:
                raise PermissionDeniedException(
                    "You cannot deactivate your own membership"
                )

            target_role = await self.role_repository.get_by_id(
                target_membership.role_id
            )

            if target_role is None:
                raise ResourceNotFoundException(
                    "Membership role not found"
                )

            if target_role.name == "ORGANIZATION_ADMIN":
                admin_count = (
                    await self.membership_repository.count_active_organization_admins(
                        organization_id
                    )
                )

                if admin_count <= 1:
                    raise PermissionDeniedException(
                        "Cannot deactivate the last active organization admin"
                    )

            deactivated_membership = (
                await self.membership_repository.update(
                    target_membership,
                    {"is_active": False},
                )
            )

            await self.audit_log_service.record_event(
                actor_id=current_user.id,
                organization_id=organization_id,
                action="membership.deactivated",
                resource_type="membership",
                resource_id=str(membership_id),
                details={
                    "user_id": str(target_membership.user_id),
                    "role": target_role.name,
                },
            )

            await self.db.commit()

            return deactivated_membership

        except Exception:
            await self.db.rollback()
            raise
