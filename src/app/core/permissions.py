from collections.abc import Callable, Iterable
from typing import Annotated
from uuid import UUID

from fastapi import Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.dependencies import get_current_user
from app.core.exceptions import (
    PermissionDeniedException,
    ResourceNotFoundException,
)
from app.database.session import get_db
from app.models.user import User
from app.repositories.membership import MembershipRepository
from app.repositories.organization import OrganizationRepository
from app.repositories.role_permission import RolePermissionRepository


def has_permission(
    granted_permissions: Iterable[str],
    required_permission: str,
) -> bool:
    granted = set(granted_permissions)

    return (
        "*" in granted
        or required_permission in granted
    )


def has_all_permissions(
    granted_permissions: Iterable[str],
    required_permissions: Iterable[str],
) -> bool:
    granted = set(granted_permissions)

    return (
        "*" in granted
        or set(required_permissions).issubset(granted)
    )


def has_any_permission(
    granted_permissions: Iterable[str],
    required_permissions: Iterable[str],
) -> bool:
    granted = set(granted_permissions)

    return (
        "*" in granted
        or bool(granted.intersection(required_permissions))
    )


def require_permissions(
    *required_permissions: str,
) -> Callable:
    if not required_permissions:
        raise ValueError(
            "At least one permission must be specified"
        )

    async def permission_dependency(
        organization_id: UUID,
        current_user: Annotated[
            User,
            Depends(get_current_user),
        ],
        db: Annotated[
            AsyncSession,
            Depends(get_db),
        ],
    ) -> User:
        organization_repository = OrganizationRepository(db)

        organization = await organization_repository.get_by_id(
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

        # Super Admin bypasses organization-level permissions.
        if current_user.is_super_admin:
            return current_user

        membership_repository = MembershipRepository(db)

        membership = (
            await membership_repository.get_active_membership_with_role(
                user_id=current_user.id,
                organization_id=organization_id,
            )
        )

        if membership is None:
            raise PermissionDeniedException(
                "Active organization membership required"
            )

        role = membership.role

        # Only the actual system Organization Admin role
        # receives administrative bypass.
        if (
            role.is_system_role
            and role.name == "ORGANIZATION_ADMIN"
        ):
            return current_user

        role_permission_repository = RolePermissionRepository(db)

        granted_permissions = (
            await role_permission_repository.get_user_permissions(
                user_id=current_user.id,
                organization_id=organization_id,
            )
        )

        if not has_all_permissions(
            granted_permissions,
            required_permissions,
        ):
            raise PermissionDeniedException()

        return current_user

    return permission_dependency


def require_super_admin(
    current_user: Annotated[
        User,
        Depends(get_current_user),
    ],
) -> User:
    if not current_user.is_super_admin:
        raise PermissionDeniedException(
            "Super Admin access required"
        )

    return current_user
