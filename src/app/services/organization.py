from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.constants import UserRole
from app.core.exceptions import ResourceConflictException
from app.models.organization import Organization
from app.models.user import User
from app.repositories.membership import MembershipRepository
from app.repositories.organization import OrganizationRepository
from app.repositories.role import RoleRepository
from app.schemas.organization import OrganizationCreate
from app.services.audit_log import AuditLogService


class OrganizationService:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db
        self.organization_repository = OrganizationRepository(db)
        self.role_repository = RoleRepository(db)
        self.membership_repository = MembershipRepository(db)
        self.audit_log_service = AuditLogService(db)

    async def create_organization(
        self,
        current_user: User,
        organization_data: OrganizationCreate,
    ) -> Organization:
        slug_exists = await self.organization_repository.slug_exists(
            organization_data.slug
        )

        if slug_exists:
            raise ResourceConflictException(
                "Organization slug already exists"
            )

        try:
            organization = await self.organization_repository.create(
                {
                    "name": organization_data.name,
                    "slug": organization_data.slug,
                    "description": organization_data.description,
                }
            )

            admin_role = await self.role_repository.create(
                {
                    "organization_id": organization.id,
                    "name": UserRole.ORGANIZATION_ADMIN.value,
                    "description": "Organization administrator",
                    "is_system_role": True,
                    "is_active": True,
                }
            )

            await self.membership_repository.create(
                {
                    "user_id": current_user.id,
                    "organization_id": organization.id,
                    "role_id": admin_role.id,
                    "is_active": True,
                }
            )

            await self.audit_log_service.record_event(
                actor_id=current_user.id,
                organization_id=organization.id,
                action="organization.created",
                resource_type="organization",
                resource_id=str(organization.id),
                details={
                    "name": organization.name,
                    "slug": organization.slug,
                },
            )

            await self.db.commit()

            return organization

        except IntegrityError as exc:
            await self.db.rollback()
            raise ResourceConflictException(
                "Organization could not be created because of a conflict"
            ) from exc

        except Exception:
            await self.db.rollback()
            raise
