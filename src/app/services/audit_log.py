from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.constants import DEFAULT_PAGE_SIZE, MAX_PAGE_SIZE
from app.core.exceptions import (
    PermissionDeniedException,
    ResourceNotFoundException,
    TenantIsolationException,
)
from app.models.audit_log import AuditLog
from app.models.user import User
from app.repositories.audit_log import AuditLogRepository
from app.repositories.membership import MembershipRepository
from app.repositories.organization import OrganizationRepository
from app.schemas.audit_log import AuditLogResponse


class AuditLogService:
    def __init__(self, db: AsyncSession) -> None:
        self.audit_log_repository = AuditLogRepository(db)
        self.organization_repository = OrganizationRepository(db)
        self.membership_repository = MembershipRepository(db)

    async def record_event(
        self,
        *,
        actor_id: UUID | None,
        organization_id: UUID | None,
        action: str,
        resource_type: str,
        resource_id: str | None = None,
        details: dict[str, Any] | None = None,
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> AuditLog:
        """Create an audit record without committing the transaction."""
        return await self.audit_log_repository.record_event(
            actor_id=actor_id,
            organization_id=organization_id,
            action=action,
            resource_type=resource_type,
            resource_id=resource_id,
            details=details,
            ip_address=ip_address,
            user_agent=user_agent,
        )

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

    async def _require_organization_admin(
        self,
        user_id: UUID,
        organization_id: UUID,
    ) -> None:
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

    async def get_organization_logs(
        self,
        current_user: User,
        organization_id: UUID,
        offset: int = 0,
        limit: int = DEFAULT_PAGE_SIZE,
    ) -> list[AuditLogResponse]:
        self._validate_pagination(offset, limit)

        await self._require_organization_admin(
            user_id=current_user.id,
            organization_id=organization_id,
        )

        logs = await self.audit_log_repository.get_organization_logs(
            organization_id=organization_id,
            offset=offset,
            limit=limit,
        )

        return [
            AuditLogResponse.model_validate(log)
            for log in logs
        ]
