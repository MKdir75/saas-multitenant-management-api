from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from sqlalchemy.exc import IntegrityError

from app.core.exceptions import (
    PermissionDeniedException,
    ResourceConflictException,
    ResourceNotFoundException,
    TenantIsolationException,
)
from app.services.role_permission import RolePermissionService


@pytest.fixture
def service():
    db = AsyncMock()
    role_permission_service = RolePermissionService(db)

    role_permission_service.organization_repository = AsyncMock()
    role_permission_service.membership_repository = AsyncMock()
    role_permission_service.role_repository = AsyncMock()
    role_permission_service.permission_repository = AsyncMock()
    role_permission_service.role_permission_repository = AsyncMock()

    return role_permission_service


@pytest.fixture
def current_user():
    return SimpleNamespace(
        id=uuid4(),
        is_super_admin=False,
    )


@pytest.fixture
def active_organization():
    return SimpleNamespace(
        id=uuid4(),
        is_active=True,
    )


@pytest.fixture
def admin_membership(current_user):
    return SimpleNamespace(
        user_id=current_user.id,
        role=SimpleNamespace(
            name="ORGANIZATION_ADMIN",
            is_system_role=True,
            is_active=True,
        ),
    )


@pytest.fixture
def organization_role(active_organization):
    return SimpleNamespace(
        id=uuid4(),
        organization_id=active_organization.id,
        is_system_role=False,
        is_active=True,
    )


@pytest.fixture
def permission():
    return SimpleNamespace(
        id=uuid4(),
        name="users.read",
        resource="users",
        action="read",
        description="Read users",
        is_system_permission=True,
        created_at=datetime.now(UTC),
    )


def setup_admin_access(
    service,
    active_organization,
    admin_membership,
):
    service.organization_repository.get_by_id.return_value = (
        active_organization
    )
    service.membership_repository.get_active_membership_with_role.return_value = (
        admin_membership
    )


@pytest.mark.asyncio
async def test_assign_permission_success(
    service,
    current_user,
    active_organization,
    admin_membership,
    organization_role,
    permission,
):
    organization_id = active_organization.id
    role_id = organization_role.id

    setup_admin_access(
        service,
        active_organization,
        admin_membership,
    )

    service.organization_repository.get_by_id_for_update.return_value = (
        active_organization
    )
    service.role_repository.get_by_id.return_value = organization_role
    service.permission_repository.get_by_id.return_value = permission
    service.role_permission_repository.permission_exists.return_value = False

    assignment = SimpleNamespace(
        role_id=role_id,
        permission_id=permission.id,
    )

    service.role_permission_repository.assign_permission.return_value = (
        assignment
    )

    result = await service.assign_permission(
        current_user,
        organization_id,
        role_id,
        permission.id,
    )

    assert result.role_id == role_id
    assert result.permission_id == permission.id

    service.role_permission_repository.assign_permission.assert_awaited_once_with(
        role_id=role_id,
        permission_id=permission.id,
    )

    service.db.commit.assert_awaited_once()
    service.db.rollback.assert_not_awaited()


@pytest.mark.asyncio
async def test_assign_duplicate_permission(
    service,
    current_user,
    active_organization,
    admin_membership,
    organization_role,
    permission,
):
    organization_id = active_organization.id

    setup_admin_access(
        service,
        active_organization,
        admin_membership,
    )

    service.organization_repository.get_by_id_for_update.return_value = (
        active_organization
    )
    service.role_repository.get_by_id.return_value = organization_role
    service.permission_repository.get_by_id.return_value = permission
    service.role_permission_repository.permission_exists.return_value = True

    with pytest.raises(
        ResourceConflictException,
        match="Permission is already assigned",
    ):
        await service.assign_permission(
            current_user,
            organization_id,
            organization_role.id,
            permission.id,
        )

    service.role_permission_repository.assign_permission.assert_not_awaited()
    service.db.commit.assert_not_awaited()
    service.db.rollback.assert_awaited_once()


@pytest.mark.asyncio
async def test_assign_permission_organization_not_found(
    service,
    current_user,
    permission,
):
    service.organization_repository.get_by_id_for_update.return_value = None

    with pytest.raises(
        ResourceNotFoundException,
        match="Organization not found",
    ):
        await service.assign_permission(
            current_user,
            uuid4(),
            uuid4(),
            permission.id,
        )

    service.role_permission_repository.assign_permission.assert_not_awaited()
    service.db.rollback.assert_awaited_once()


@pytest.mark.asyncio
async def test_assign_permission_inactive_organization(
    service,
    current_user,
    permission,
):
    organization = SimpleNamespace(
        id=uuid4(),
        is_active=False,
    )

    service.organization_repository.get_by_id_for_update.return_value = (
        organization
    )

    with pytest.raises(
        PermissionDeniedException,
        match="Organization is inactive",
    ):
        await service.assign_permission(
            current_user,
            organization.id,
            uuid4(),
            permission.id,
        )

    service.role_permission_repository.assign_permission.assert_not_awaited()
    service.db.rollback.assert_awaited_once()


@pytest.mark.asyncio
async def test_assign_permission_requires_active_membership(
    service,
    current_user,
    active_organization,
    permission,
):
    service.organization_repository.get_by_id_for_update.return_value = (
        active_organization
    )
    service.organization_repository.get_by_id.return_value = (
        active_organization
    )
    service.membership_repository.get_active_membership_with_role.return_value = (
        None
    )

    with pytest.raises(TenantIsolationException):
        await service.assign_permission(
            current_user,
            active_organization.id,
            uuid4(),
            permission.id,
        )

    service.role_permission_repository.assign_permission.assert_not_awaited()
    service.db.rollback.assert_awaited_once()


@pytest.mark.asyncio
async def test_assign_permission_rejects_non_admin(
    service,
    current_user,
    active_organization,
    permission,
):
    regular_membership = SimpleNamespace(
        user_id=current_user.id,
        role=SimpleNamespace(
            name="MEMBER",
            is_system_role=False,
            is_active=True,
        ),
    )

    service.organization_repository.get_by_id_for_update.return_value = (
        active_organization
    )
    service.organization_repository.get_by_id.return_value = (
        active_organization
    )
    service.membership_repository.get_active_membership_with_role.return_value = (
        regular_membership
    )

    with pytest.raises(PermissionDeniedException):
        await service.assign_permission(
            current_user,
            active_organization.id,
            uuid4(),
            permission.id,
        )

    service.role_permission_repository.assign_permission.assert_not_awaited()
    service.db.rollback.assert_awaited_once()


@pytest.mark.asyncio
async def test_assign_permission_rejects_custom_role_impersonating_admin(
    service,
    current_user,
    active_organization,
    permission,
):
    custom_admin_membership = SimpleNamespace(
        user_id=current_user.id,
        role=SimpleNamespace(
            name="ORGANIZATION_ADMIN",
            is_system_role=False,
            is_active=True,
        ),
    )

    service.organization_repository.get_by_id_for_update.return_value = (
        active_organization
    )
    service.organization_repository.get_by_id.return_value = (
        active_organization
    )
    service.membership_repository.get_active_membership_with_role.return_value = (
        custom_admin_membership
    )

    with pytest.raises(PermissionDeniedException):
        await service.assign_permission(
            current_user,
            active_organization.id,
            uuid4(),
            permission.id,
        )

    service.role_permission_repository.assign_permission.assert_not_awaited()
    service.db.rollback.assert_awaited_once()


@pytest.mark.asyncio
async def test_assign_permission_role_not_found(
    service,
    current_user,
    active_organization,
    admin_membership,
    permission,
):
    setup_admin_access(
        service,
        active_organization,
        admin_membership,
    )

    service.organization_repository.get_by_id_for_update.return_value = (
        active_organization
    )
    service.role_repository.get_by_id.return_value = None

    with pytest.raises(
        ResourceNotFoundException,
        match="Role not found",
    ):
        await service.assign_permission(
            current_user,
            active_organization.id,
            uuid4(),
            permission.id,
        )

    service.role_permission_repository.assign_permission.assert_not_awaited()
    service.db.rollback.assert_awaited_once()


@pytest.mark.asyncio
async def test_assign_permission_rejects_foreign_role(
    service,
    current_user,
    active_organization,
    admin_membership,
    permission,
):
    foreign_role = SimpleNamespace(
        id=uuid4(),
        organization_id=uuid4(),
        is_active=True,
    )

    setup_admin_access(
        service,
        active_organization,
        admin_membership,
    )

    service.organization_repository.get_by_id_for_update.return_value = (
        active_organization
    )
    service.role_repository.get_by_id.return_value = foreign_role

    with pytest.raises(TenantIsolationException):
        await service.assign_permission(
            current_user,
            active_organization.id,
            foreign_role.id,
            permission.id,
        )

    service.role_permission_repository.assign_permission.assert_not_awaited()
    service.db.rollback.assert_awaited_once()


@pytest.mark.asyncio
async def test_assign_permission_rejects_inactive_role(
    service,
    current_user,
    active_organization,
    admin_membership,
    permission,
):
    inactive_role = SimpleNamespace(
        id=uuid4(),
        organization_id=active_organization.id,
        is_system_role=False,
        is_active=False,
    )

    setup_admin_access(
        service,
        active_organization,
        admin_membership,
    )

    service.organization_repository.get_by_id_for_update.return_value = (
        active_organization
    )
    service.role_repository.get_by_id.return_value = inactive_role

    with pytest.raises(
        PermissionDeniedException,
        match="Role is inactive",
    ):
        await service.assign_permission(
            current_user,
            active_organization.id,
            inactive_role.id,
            permission.id,
        )

    service.role_permission_repository.assign_permission.assert_not_awaited()
    service.db.rollback.assert_awaited_once()


@pytest.mark.asyncio
async def test_assign_permission_not_found(
    service,
    current_user,
    active_organization,
    admin_membership,
    organization_role,
):
    setup_admin_access(
        service,
        active_organization,
        admin_membership,
    )

    service.organization_repository.get_by_id_for_update.return_value = (
        active_organization
    )
    service.role_repository.get_by_id.return_value = organization_role
    service.permission_repository.get_by_id.return_value = None

    with pytest.raises(
        ResourceNotFoundException,
        match="Permission not found",
    ):
        await service.assign_permission(
            current_user,
            active_organization.id,
            organization_role.id,
            uuid4(),
        )

    service.role_permission_repository.assign_permission.assert_not_awaited()
    service.db.rollback.assert_awaited_once()


@pytest.mark.asyncio
async def test_assign_permission_integrity_error(
    service,
    current_user,
    active_organization,
    admin_membership,
    organization_role,
    permission,
):
    setup_admin_access(
        service,
        active_organization,
        admin_membership,
    )

    service.organization_repository.get_by_id_for_update.return_value = (
        active_organization
    )
    service.role_repository.get_by_id.return_value = organization_role
    service.permission_repository.get_by_id.return_value = permission
    service.role_permission_repository.permission_exists.return_value = False

    service.role_permission_repository.assign_permission.side_effect = (
        IntegrityError(
            "INSERT",
            {},
            Exception("Unique constraint violation"),
        )
    )

    with pytest.raises(ResourceConflictException):
        await service.assign_permission(
            current_user,
            active_organization.id,
            organization_role.id,
            permission.id,
        )

    service.db.rollback.assert_awaited_once()
    service.db.commit.assert_not_awaited()


@pytest.mark.asyncio
async def test_get_role_permissions_success(
    service,
    current_user,
    active_organization,
    admin_membership,
    organization_role,
    permission,
):
    setup_admin_access(
        service,
        active_organization,
        admin_membership,
    )

    service.role_repository.get_by_id.return_value = organization_role

    service.role_permission_repository.get_role_permissions.return_value = [
        permission
    ]

    result = await service.get_role_permissions(
        current_user,
        active_organization.id,
        organization_role.id,
    )

    assert result.role_id == organization_role.id
    assert len(result.permissions) == 1
    assert result.permissions[0].id == permission.id

    service.role_permission_repository.get_role_permissions.assert_awaited_once_with(
        role_id=organization_role.id,
    )


@pytest.mark.asyncio
async def test_get_role_permissions_organization_not_found(
    service,
    current_user,
    organization_role,
):
    service.organization_repository.get_by_id.return_value = None

    with pytest.raises(
        ResourceNotFoundException,
        match="Organization not found",
    ):
        await service.get_role_permissions(
            current_user,
            uuid4(),
            organization_role.id,
        )


@pytest.mark.asyncio
async def test_get_role_permissions_role_not_found(
    service,
    current_user,
    active_organization,
    admin_membership,
):
    setup_admin_access(
        service,
        active_organization,
        admin_membership,
    )

    service.role_repository.get_by_id.return_value = None

    with pytest.raises(
        ResourceNotFoundException,
        match="Role not found",
    ):
        await service.get_role_permissions(
            current_user,
            active_organization.id,
            uuid4(),
        )


@pytest.mark.asyncio
async def test_get_role_permissions_rejects_foreign_role(
    service,
    current_user,
    active_organization,
    admin_membership,
):
    foreign_role = SimpleNamespace(
        id=uuid4(),
        organization_id=uuid4(),
        is_active=True,
    )

    setup_admin_access(
        service,
        active_organization,
        admin_membership,
    )

    service.role_repository.get_by_id.return_value = foreign_role

    with pytest.raises(TenantIsolationException):
        await service.get_role_permissions(
            current_user,
            active_organization.id,
            foreign_role.id,
        )


@pytest.mark.asyncio
async def test_get_role_permissions_rejects_inactive_role(
    service,
    current_user,
    active_organization,
    admin_membership,
):
    inactive_role = SimpleNamespace(
        id=uuid4(),
        organization_id=active_organization.id,
        is_system_role=False,
        is_active=False,
    )

    setup_admin_access(
        service,
        active_organization,
        admin_membership,
    )

    service.role_repository.get_by_id.return_value = inactive_role

    with pytest.raises(
        PermissionDeniedException,
        match="Role is inactive",
    ):
        await service.get_role_permissions(
            current_user,
            active_organization.id,
            inactive_role.id,
        )


@pytest.mark.asyncio
async def test_remove_permission_success(
    service,
    current_user,
    active_organization,
    admin_membership,
    organization_role,
    permission,
):
    setup_admin_access(
        service,
        active_organization,
        admin_membership,
    )

    service.organization_repository.get_by_id_for_update.return_value = (
        active_organization
    )
    service.role_repository.get_by_id.return_value = organization_role
    service.role_permission_repository.remove_permission.return_value = True

    result = await service.remove_permission(
        current_user,
        active_organization.id,
        organization_role.id,
        permission.id,
    )

    assert result is None

    service.role_permission_repository.remove_permission.assert_awaited_once_with(
        role_id=organization_role.id,
        permission_id=permission.id,
    )

    service.db.commit.assert_awaited_once()
    service.db.rollback.assert_not_awaited()


@pytest.mark.asyncio
async def test_remove_unassigned_permission(
    service,
    current_user,
    active_organization,
    admin_membership,
    organization_role,
    permission,
):
    setup_admin_access(
        service,
        active_organization,
        admin_membership,
    )

    service.organization_repository.get_by_id_for_update.return_value = (
        active_organization
    )
    service.role_repository.get_by_id.return_value = organization_role
    service.role_permission_repository.remove_permission.return_value = False

    with pytest.raises(
        ResourceNotFoundException,
        match="Permission assignment not found",
    ):
        await service.remove_permission(
            current_user,
            active_organization.id,
            organization_role.id,
            permission.id,
        )

    service.db.commit.assert_not_awaited()
    service.db.rollback.assert_awaited_once()


@pytest.mark.asyncio
async def test_remove_permission_commit_error_rolls_back(
    service,
    current_user,
    active_organization,
    admin_membership,
    organization_role,
    permission,
):
    setup_admin_access(
        service,
        active_organization,
        admin_membership,
    )

    service.organization_repository.get_by_id_for_update.return_value = (
        active_organization
    )
    service.role_repository.get_by_id.return_value = organization_role
    service.role_permission_repository.remove_permission.return_value = True

    service.db.commit.side_effect = RuntimeError(
        "Database commit failed"
    )

    with pytest.raises(
        RuntimeError,
        match="Database commit failed",
    ):
        await service.remove_permission(
            current_user,
            active_organization.id,
            organization_role.id,
            permission.id,
        )

    service.db.commit.assert_awaited_once()
    service.db.rollback.assert_awaited_once()
