from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from app.core.exceptions import (
    PermissionDeniedException,
    ResourceNotFoundException,
    TenantIsolationException,
)
from app.services.membership import MembershipService


@pytest.fixture
def service():
    db = AsyncMock()
    membership_service = MembershipService(db)

    membership_service.membership_repository = AsyncMock()
    membership_service.organization_repository = AsyncMock()
    membership_service.role_repository = AsyncMock()
    membership_service.audit_log_service = AsyncMock()

    return membership_service


@pytest.fixture
def current_user():
    return SimpleNamespace(id=uuid4())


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
        role=SimpleNamespace(name="ORGANIZATION_ADMIN"),
    )


@pytest.mark.asyncio
async def test_get_my_memberships_success(
    service,
    current_user,
):
    memberships = [
        SimpleNamespace(id=uuid4()),
        SimpleNamespace(id=uuid4()),
    ]

    service.membership_repository.get_user_memberships.return_value = (
        memberships
    )

    result = await service.get_my_memberships(current_user)

    assert result == memberships

    service.membership_repository.get_user_memberships.assert_awaited_once_with(
        user_id=current_user.id,
        offset=0,
        limit=20,
    )


@pytest.mark.parametrize(
    ("offset", "limit", "message"),
    [
        (-1, 20, "Offset cannot be negative"),
        (0, 0, "Limit must be between 1 and 100"),
        (0, 101, "Limit must be between 1 and 100"),
    ],
)
def test_get_my_memberships_invalid_pagination(
    service,
    current_user,
    offset,
    limit,
    message,
):
    with pytest.raises(ValueError, match=message):
        service._validate_pagination(offset, limit)


@pytest.mark.asyncio
async def test_get_organization_members_organization_not_found(
    service,
    current_user,
):
    organization_id = uuid4()

    service.organization_repository.get_by_id.return_value = None

    with pytest.raises(
        ResourceNotFoundException,
        match="Organization not found",
    ):
        await service.get_organization_members(
            current_user,
            organization_id,
        )


@pytest.mark.asyncio
async def test_get_organization_members_inactive_organization(
    service,
    current_user,
):
    organization_id = uuid4()

    service.organization_repository.get_by_id.return_value = (
        SimpleNamespace(is_active=False)
    )

    with pytest.raises(
        PermissionDeniedException,
        match="Organization is inactive",
    ):
        await service.get_organization_members(
            current_user,
            organization_id,
        )


@pytest.mark.asyncio
async def test_get_organization_members_requires_admin(
    service,
    current_user,
    active_organization,
):
    organization_id = active_organization.id

    service.organization_repository.get_by_id.return_value = (
        active_organization
    )

    service.membership_repository.get_active_membership_with_role.return_value = (
        None
    )

    with pytest.raises(TenantIsolationException):
        await service.get_organization_members(
            current_user,
            organization_id,
        )


@pytest.mark.asyncio
async def test_get_organization_members_success(
    service,
    current_user,
    active_organization,
    admin_membership,
):
    organization_id = active_organization.id
    expected_members = [
        SimpleNamespace(id=uuid4()),
        SimpleNamespace(id=uuid4()),
    ]

    service.organization_repository.get_by_id.return_value = (
        active_organization
    )

    service.membership_repository.get_active_membership_with_role.return_value = (
        admin_membership
    )

    service.membership_repository.get_organization_members.return_value = (
        expected_members
    )

    result = await service.get_organization_members(
        current_user,
        organization_id,
    )

    assert result == expected_members

    service.membership_repository.get_organization_members.assert_awaited_once_with(
        organization_id=organization_id,
        offset=0,
        limit=20,
    )


@pytest.mark.asyncio
async def test_update_member_role_success(
    service,
    current_user,
    active_organization,
    admin_membership,
):
    organization_id = active_organization.id
    membership_id = uuid4()
    new_role_id = uuid4()
    target_user_id = uuid4()

    target_membership = SimpleNamespace(
        id=membership_id,
        user_id=target_user_id,
        organization_id=organization_id,
        role_id=uuid4(),
        is_active=True,
    )

    new_role = SimpleNamespace(
        id=new_role_id,
        organization_id=organization_id,
        name="MANAGER",
        is_active=True,
    )

    current_role = SimpleNamespace(name="MEMBER")

    service.organization_repository.get_by_id_for_update.return_value = (
        active_organization
    )

    service.membership_repository.get_active_membership_with_role.return_value = (
        admin_membership
    )

    service.membership_repository.get_by_id_and_organization.return_value = (
        target_membership
    )

    service.role_repository.get_by_id.side_effect = [
        new_role,
        current_role,
    ]

    service.membership_repository.update.return_value = target_membership

    result = await service.update_member_role(
        current_user,
        organization_id,
        membership_id,
        new_role_id,
    )

    assert result == target_membership

    service.membership_repository.update.assert_awaited_once_with(
        target_membership,
        {"role_id": new_role_id},
    )

    service.audit_log_service.record_event.assert_awaited_once_with(
        actor_id=current_user.id,
        organization_id=organization_id,
        action="membership.role_updated",
        resource_type="membership",
        resource_id=str(membership_id),
        details={
            "user_id": str(target_user_id),
            "old_role": "MEMBER",
            "new_role": "MANAGER",
        },
    )

    service.db.commit.assert_awaited_once()
    service.db.rollback.assert_not_awaited()


@pytest.mark.asyncio
async def test_update_member_role_rolls_back_when_audit_fails(
    service,
    current_user,
    active_organization,
    admin_membership,
):
    organization_id = active_organization.id
    membership_id = uuid4()
    new_role_id = uuid4()

    target_membership = SimpleNamespace(
        id=membership_id,
        user_id=uuid4(),
        role_id=uuid4(),
        is_active=True,
    )

    new_role = SimpleNamespace(
        id=new_role_id,
        organization_id=organization_id,
        name="MANAGER",
        is_active=True,
    )

    current_role = SimpleNamespace(name="MEMBER")

    service.organization_repository.get_by_id_for_update.return_value = (
        active_organization
    )

    service.membership_repository.get_active_membership_with_role.return_value = (
        admin_membership
    )

    service.membership_repository.get_by_id_and_organization.return_value = (
        target_membership
    )

    service.role_repository.get_by_id.side_effect = [
        new_role,
        current_role,
    ]

    service.membership_repository.update.return_value = target_membership

    service.audit_log_service.record_event.side_effect = RuntimeError(
        "Audit database error"
    )

    with pytest.raises(RuntimeError, match="Audit database error"):
        await service.update_member_role(
            current_user,
            organization_id,
            membership_id,
            new_role_id,
        )

    service.membership_repository.update.assert_awaited_once()
    service.db.rollback.assert_awaited_once()
    service.db.commit.assert_not_awaited()


@pytest.mark.asyncio
async def test_update_member_role_rejects_other_organization_role(
    service,
    current_user,
    active_organization,
    admin_membership,
):
    organization_id = active_organization.id
    membership_id = uuid4()
    new_role_id = uuid4()

    target_membership = SimpleNamespace(
        id=membership_id,
        user_id=uuid4(),
        is_active=True,
    )

    foreign_role = SimpleNamespace(
        id=new_role_id,
        organization_id=uuid4(),
        name="MANAGER",
        is_active=True,
    )

    service.organization_repository.get_by_id_for_update.return_value = (
        active_organization
    )

    service.membership_repository.get_active_membership_with_role.return_value = (
        admin_membership
    )

    service.membership_repository.get_by_id_and_organization.return_value = (
        target_membership
    )

    service.role_repository.get_by_id.return_value = foreign_role

    with pytest.raises(TenantIsolationException):
        await service.update_member_role(
            current_user,
            organization_id,
            membership_id,
            new_role_id,
        )

    service.db.rollback.assert_awaited_once()
    service.db.commit.assert_not_awaited()


@pytest.mark.asyncio
async def test_update_member_role_protects_last_admin(
    service,
    current_user,
    active_organization,
    admin_membership,
):
    organization_id = active_organization.id
    membership_id = uuid4()
    new_role_id = uuid4()

    target_membership = SimpleNamespace(
        id=membership_id,
        user_id=uuid4(),
        role_id=uuid4(),
        is_active=True,
    )

    new_role = SimpleNamespace(
        id=new_role_id,
        organization_id=organization_id,
        name="MEMBER",
        is_active=True,
    )

    current_role = SimpleNamespace(name="ORGANIZATION_ADMIN")

    service.organization_repository.get_by_id_for_update.return_value = (
        active_organization
    )

    service.membership_repository.get_active_membership_with_role.return_value = (
        admin_membership
    )

    service.membership_repository.get_by_id_and_organization.return_value = (
        target_membership
    )

    service.role_repository.get_by_id.side_effect = [
        new_role,
        current_role,
    ]

    service.membership_repository.count_active_organization_admins.return_value = (
        1
    )

    with pytest.raises(
        PermissionDeniedException,
        match="Cannot demote the last active organization admin",
    ):
        await service.update_member_role(
            current_user,
            organization_id,
            membership_id,
            new_role_id,
        )

    service.db.rollback.assert_awaited_once()
    service.db.commit.assert_not_awaited()


@pytest.mark.asyncio
async def test_deactivate_member_success(
    service,
    current_user,
    active_organization,
    admin_membership,
):
    organization_id = active_organization.id
    membership_id = uuid4()
    target_user_id = uuid4()

    target_membership = SimpleNamespace(
        id=membership_id,
        user_id=target_user_id,
        role_id=uuid4(),
        is_active=True,
    )

    target_role = SimpleNamespace(name="MEMBER")

    service.organization_repository.get_by_id_for_update.return_value = (
        active_organization
    )

    service.membership_repository.get_active_membership_with_role.return_value = (
        admin_membership
    )

    service.membership_repository.get_by_id_and_organization.return_value = (
        target_membership
    )

    service.role_repository.get_by_id.return_value = target_role

    service.membership_repository.update.return_value = target_membership

    result = await service.deactivate_member(
        current_user,
        organization_id,
        membership_id,
    )

    assert result == target_membership

    service.membership_repository.update.assert_awaited_once_with(
        target_membership,
        {"is_active": False},
    )

    service.audit_log_service.record_event.assert_awaited_once_with(
        actor_id=current_user.id,
        organization_id=organization_id,
        action="membership.deactivated",
        resource_type="membership",
        resource_id=str(membership_id),
        details={
            "user_id": str(target_user_id),
            "role": "MEMBER",
        },
    )

    service.db.commit.assert_awaited_once()
    service.db.rollback.assert_not_awaited()


@pytest.mark.asyncio
async def test_deactivate_member_rolls_back_when_audit_fails(
    service,
    current_user,
    active_organization,
    admin_membership,
):
    organization_id = active_organization.id
    membership_id = uuid4()

    target_membership = SimpleNamespace(
        id=membership_id,
        user_id=uuid4(),
        role_id=uuid4(),
        is_active=True,
    )

    target_role = SimpleNamespace(name="MEMBER")

    service.organization_repository.get_by_id_for_update.return_value = (
        active_organization
    )

    service.membership_repository.get_active_membership_with_role.return_value = (
        admin_membership
    )

    service.membership_repository.get_by_id_and_organization.return_value = (
        target_membership
    )

    service.role_repository.get_by_id.return_value = target_role

    service.membership_repository.update.return_value = target_membership

    service.audit_log_service.record_event.side_effect = RuntimeError(
        "Audit database error"
    )

    with pytest.raises(RuntimeError, match="Audit database error"):
        await service.deactivate_member(
            current_user,
            organization_id,
            membership_id,
        )

    service.membership_repository.update.assert_awaited_once()
    service.db.rollback.assert_awaited_once()
    service.db.commit.assert_not_awaited()


@pytest.mark.asyncio
async def test_deactivate_member_protects_last_admin(
    service,
    current_user,
    active_organization,
    admin_membership,
):
    organization_id = active_organization.id
    membership_id = uuid4()

    target_membership = SimpleNamespace(
        id=membership_id,
        user_id=uuid4(),
        role_id=uuid4(),
        is_active=True,
    )

    target_role = SimpleNamespace(name="ORGANIZATION_ADMIN")

    service.organization_repository.get_by_id_for_update.return_value = (
        active_organization
    )

    service.membership_repository.get_active_membership_with_role.return_value = (
        admin_membership
    )

    service.membership_repository.get_by_id_and_organization.return_value = (
        target_membership
    )

    service.role_repository.get_by_id.return_value = target_role

    service.membership_repository.count_active_organization_admins.return_value = (
        1
    )

    with pytest.raises(
        PermissionDeniedException,
        match="Cannot deactivate the last active organization admin",
    ):
        await service.deactivate_member(
            current_user,
            organization_id,
            membership_id,
        )

    service.db.rollback.assert_awaited_once()
    service.db.commit.assert_not_awaited()


@pytest.mark.asyncio
async def test_deactivate_member_rejects_self_deactivation(
    service,
    current_user,
    active_organization,
    admin_membership,
):
    organization_id = active_organization.id
    membership_id = uuid4()

    target_membership = SimpleNamespace(
        id=membership_id,
        user_id=current_user.id,
        is_active=True,
    )

    service.organization_repository.get_by_id_for_update.return_value = (
        active_organization
    )

    service.membership_repository.get_active_membership_with_role.return_value = (
        admin_membership
    )

    service.membership_repository.get_by_id_and_organization.return_value = (
        target_membership
    )

    with pytest.raises(
        PermissionDeniedException,
        match="You cannot deactivate your own membership",
    ):
        await service.deactivate_member(
            current_user,
            organization_id,
            membership_id,
        )

    service.db.rollback.assert_awaited_once()
    service.db.commit.assert_not_awaited()
