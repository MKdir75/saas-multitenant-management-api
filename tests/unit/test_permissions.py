from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from app.core.exceptions import (
    PermissionDeniedException,
    ResourceNotFoundException,
)
from app.core.permissions import require_permissions


@pytest.fixture
def organization_id():
    return uuid4()


@pytest.fixture
def current_user():
    return SimpleNamespace(
        id=uuid4(),
        is_super_admin=False,
    )


@pytest.fixture
def active_organization():
    return SimpleNamespace(
        is_active=True,
    )


@pytest.fixture
def custom_role():
    return SimpleNamespace(
        id=uuid4(),
        name="CUSTOM_ROLE",
        is_system_role=False,
    )


@pytest.fixture
def active_membership(custom_role):
    return SimpleNamespace(
        is_active=True,
        role=custom_role,
    )


@pytest.fixture
def repositories(monkeypatch):
    import app.core.permissions as permissions_module

    organization_repository = SimpleNamespace(
        get_by_id=AsyncMock(
            return_value=SimpleNamespace(is_active=True)
        )
    )

    membership_repository = SimpleNamespace(
        get_active_membership_with_role=AsyncMock(
            return_value=SimpleNamespace(
                role=SimpleNamespace(
                    name="CUSTOM_ROLE",
                    is_system_role=False,
                )
            )
        )
    )

    role_permission_repository = SimpleNamespace(
        get_user_permissions=AsyncMock(
            return_value=["users.read"]
        )
    )

    monkeypatch.setattr(
        permissions_module,
        "OrganizationRepository",
        lambda db: organization_repository,
    )

    monkeypatch.setattr(
        permissions_module,
        "MembershipRepository",
        lambda db: membership_repository,
    )

    monkeypatch.setattr(
        permissions_module,
        "RolePermissionRepository",
        lambda db: role_permission_repository,
    )

    return SimpleNamespace(
        organization=organization_repository,
        membership=membership_repository,
        role_permission=role_permission_repository,
    )


@pytest.mark.asyncio
async def test_super_admin_bypasses_membership_and_permissions(
    organization_id,
    repositories,
):
    user = SimpleNamespace(
        id=uuid4(),
        is_super_admin=True,
    )

    dependency = require_permissions("users.delete")

    result = await dependency(
        organization_id=organization_id,
        current_user=user,
        db=object(),
    )

    assert result is user

    repositories.membership.get_active_membership_with_role.assert_not_awaited()
    repositories.role_permission.get_user_permissions.assert_not_awaited()


@pytest.mark.asyncio
async def test_organization_admin_bypasses_custom_permissions(
    organization_id,
    repositories,
):
    user = SimpleNamespace(
        id=uuid4(),
        is_super_admin=False,
    )

    repositories.membership.get_active_membership_with_role.return_value = (
        SimpleNamespace(
            role=SimpleNamespace(
                name="ORGANIZATION_ADMIN",
                is_system_role=True,
            )
        )
    )

    dependency = require_permissions("users.delete")

    result = await dependency(
        organization_id=organization_id,
        current_user=user,
        db=object(),
    )

    assert result is user

    repositories.role_permission.get_user_permissions.assert_not_awaited()


@pytest.mark.asyncio
async def test_custom_role_with_required_permission_is_allowed(
    organization_id,
    current_user,
    repositories,
):
    dependency = require_permissions("users.read")

    result = await dependency(
        organization_id=organization_id,
        current_user=current_user,
        db=object(),
    )

    assert result is current_user

    repositories.role_permission.get_user_permissions.assert_awaited_once_with(
        user_id=current_user.id,
        organization_id=organization_id,
    )


@pytest.mark.asyncio
async def test_custom_role_without_required_permission_is_denied(
    organization_id,
    current_user,
    repositories,
):
    repositories.role_permission.get_user_permissions.return_value = [
        "users.read"
    ]

    dependency = require_permissions("users.delete")

    with pytest.raises(PermissionDeniedException):
        await dependency(
            organization_id=organization_id,
            current_user=current_user,
            db=object(),
        )


@pytest.mark.asyncio
async def test_multiple_required_permissions_require_all(
    organization_id,
    current_user,
    repositories,
):
    repositories.role_permission.get_user_permissions.return_value = [
        "users.read"
    ]

    dependency = require_permissions(
        "users.read",
        "users.update",
    )

    with pytest.raises(PermissionDeniedException):
        await dependency(
            organization_id=organization_id,
            current_user=current_user,
            db=object(),
        )


@pytest.mark.asyncio
async def test_missing_organization_is_rejected(
    organization_id,
    current_user,
    repositories,
):
    repositories.organization.get_by_id.return_value = None

    dependency = require_permissions("users.read")

    with pytest.raises(ResourceNotFoundException):
        await dependency(
            organization_id=organization_id,
            current_user=current_user,
            db=object(),
        )

    repositories.membership.get_active_membership_with_role.assert_not_awaited()


@pytest.mark.asyncio
async def test_inactive_organization_is_rejected(
    organization_id,
    current_user,
    repositories,
):
    repositories.organization.get_by_id.return_value = (
        SimpleNamespace(is_active=False)
    )

    dependency = require_permissions("users.read")

    with pytest.raises(PermissionDeniedException):
        await dependency(
            organization_id=organization_id,
            current_user=current_user,
            db=object(),
        )

    repositories.membership.get_active_membership_with_role.assert_not_awaited()


@pytest.mark.asyncio
async def test_user_without_active_membership_is_rejected(
    organization_id,
    current_user,
    repositories,
):
    repositories.membership.get_active_membership_with_role.return_value = (
        None
    )

    dependency = require_permissions("users.read")

    with pytest.raises(PermissionDeniedException):
        await dependency(
            organization_id=organization_id,
            current_user=current_user,
            db=object(),
        )

    repositories.role_permission.get_user_permissions.assert_not_awaited()


@pytest.mark.asyncio
async def test_custom_role_cannot_claim_admin_by_name_only(
    organization_id,
    current_user,
    repositories,
):
    repositories.membership.get_active_membership_with_role.return_value = (
        SimpleNamespace(
            role=SimpleNamespace(
                name="ORGANIZATION_ADMIN",
                is_system_role=False,
            )
        )
    )

    repositories.role_permission.get_user_permissions.return_value = []

    dependency = require_permissions("users.read")

    with pytest.raises(PermissionDeniedException):
        await dependency(
            organization_id=organization_id,
            current_user=current_user,
            db=object(),
        )

    repositories.role_permission.get_user_permissions.assert_awaited_once()
