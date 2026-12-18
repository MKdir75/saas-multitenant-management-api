from uuid import UUID

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.constants import DEFAULT_PAGE_SIZE, MAX_PAGE_SIZE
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
from app.repositories.role import RoleRepository
from app.schemas.role import RoleCreate, RoleUpdate


class RoleService:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db
        self.role_repository = RoleRepository(db)
        self.organization_repository = OrganizationRepository(db)
        self.membership_repository = MembershipRepository(db)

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

    async def create_role(
        self,
        current_user: User,
        organization_id: UUID,
        role_data: RoleCreate,
    ) -> Role:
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

            role_name = role_data.name.strip().upper()

            if len(role_name) < 2:
                raise ValueError(
                    "Role name must contain at least 2 characters"
                )

            existing_role = await self.role_repository.get_by_name(
                name=role_name,
                organization_id=organization_id,
            )

            if existing_role is not None:
                raise ResourceConflictException(
                    "Role name already exists in this organization"
                )

            role = await self.role_repository.create(
                {
                    "organization_id": organization_id,
                    "name": role_name,
                    "description": role_data.description,
                    "is_system_role": False,
                    "is_active": True,
                }
            )

            await self.db.commit()
            return role

        except IntegrityError as exc:
            await self.db.rollback()
            raise ResourceConflictException(
                "Role could not be created because of a conflict"
            ) from exc

        except Exception:
            await self.db.rollback()
            raise

    async def get_organization_roles(
        self,
        current_user: User,
        organization_id: UUID,
        offset: int = 0,
        limit: int = DEFAULT_PAGE_SIZE,
    ) -> list[Role]:
        self._validate_pagination(offset, limit)

        await self._require_organization_admin(
            current_user=current_user,
            organization_id=organization_id,
        )

        return await self.role_repository.get_organization_roles(
            organization_id=organization_id,
            offset=offset,
            limit=limit,
        )

    async def update_role(
        self,
        current_user: User,
        organization_id: UUID,
        role_id: UUID,
        role_data: RoleUpdate,
    ) -> Role:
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

            role = await self.role_repository.get_by_id(role_id)

            if role is None:
                raise ResourceNotFoundException("Role not found")

            if role.organization_id != organization_id:
                raise TenantIsolationException(
                    "Role does not belong to this organization"
                )

            if role.is_system_role:
                raise PermissionDeniedException(
                    "System roles cannot be modified"
                )

            update_data = role_data.model_dump(exclude_unset=True)

            if "name" in update_data:
                role_name = update_data["name"].strip().upper()

                if len(role_name) < 2:
                    raise ValueError(
                        "Role name must contain at least 2 characters"
                    )

                existing_role = await self.role_repository.get_by_name(
                    name=role_name,
                    organization_id=organization_id,
                )

                if (
                    existing_role is not None
                    and existing_role.id != role.id
                ):
                    raise ResourceConflictException(
                        "Role name already exists in this organization"
                    )

                update_data["name"] = role_name

            updated_role = await self.role_repository.update(
                role,
                update_data,
            )

            await self.db.commit()
            return updated_role

        except IntegrityError as exc:
            await self.db.rollback()
            raise ResourceConflictException(
                "Role could not be updated because of a conflict"
            ) from exc

        except Exception:
            await self.db.rollback()
            raise
