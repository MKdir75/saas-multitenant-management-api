from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from sqlalchemy.exc import IntegrityError

from app.core.constants import InvitationStatus
from app.core.exceptions import (
    PermissionDeniedException,
    ResourceConflictException,
    ResourceNotFoundException,
    TenantIsolationException,
)
from app.services.invitation import InvitationService


@pytest.fixture
def service():
    db = AsyncMock()
    invitation_service = InvitationService(db)

    invitation_service.invitation_repository = AsyncMock()
    invitation_service.membership_repository = AsyncMock()
    invitation_service.organization_repository = AsyncMock()
    invitation_service.role_repository = AsyncMock()
    invitation_service.user_repository = AsyncMock()

    return invitation_service


@pytest.fixture
def current_user():
    return SimpleNamespace(
        id=uuid4(),
        email="admin@example.com",
        is_active=True,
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
        role=SimpleNamespace(name="ORGANIZATION_ADMIN"),
    )


@pytest.fixture
def organization_role(active_organization):
    return SimpleNamespace(
        id=uuid4(),
        organization_id=active_organization.id,
        is_active=True,
        name="MEMBER",
    )


@pytest.fixture
def invitation(active_organization, current_user, organization_role):
    return SimpleNamespace(
        id=uuid4(),
        organization_id=active_organization.id,
        invited_by_id=current_user.id,
        role_id=organization_role.id,
        email="invitee@example.com",
        token_hash="stored_token_hash",
        status=InvitationStatus.PENDING.value,
        expires_at=datetime.now(UTC) + timedelta(days=7),
        accepted_at=None,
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


def setup_create_invitation(
    service,
    active_organization,
    admin_membership,
    organization_role,
    invitation,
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
    service.user_repository.get_by_email.return_value = None
    service.invitation_repository.get_pending_invitation.return_value = None
    service.invitation_repository.create.return_value = invitation


@pytest.mark.asyncio
async def test_create_invitation_success(
    service,
    current_user,
    active_organization,
    admin_membership,
    organization_role,
    invitation,
):
    setup_create_invitation(
        service,
        active_organization,
        admin_membership,
        organization_role,
        invitation,
    )

    invitation_data = SimpleNamespace(
        email="  Invitee@Example.com  ",
        role_id=organization_role.id,
    )

    result, raw_token = await service.create_invitation(
        current_user,
        active_organization.id,
        invitation_data,
    )

    assert result == invitation
    assert raw_token
    assert len(raw_token) >= 32

    create_data = (
        service.invitation_repository.create.await_args.args[0]
    )

    assert create_data["email"] == "invitee@example.com"
    assert create_data["organization_id"] == active_organization.id
    assert create_data["invited_by_id"] == current_user.id
    assert create_data["role_id"] == organization_role.id
    assert create_data["status"] == InvitationStatus.PENDING.value
    assert create_data["token_hash"] != raw_token
    assert len(create_data["token_hash"]) == 64

    service.db.commit.assert_awaited_once()
    service.db.rollback.assert_not_awaited()


def test_hash_token_returns_sha256_hash(service):
    raw_token = "sample_invitation_token"

    hashed_token = service._hash_token(raw_token)

    assert hashed_token != raw_token
    assert len(hashed_token) == 64
    assert hashed_token == service._hash_token(raw_token)


@pytest.mark.parametrize(
    ("offset", "limit", "message"),
    [
        (-1, 20, "Offset cannot be negative"),
        (0, 0, "Limit must be between 1 and 100"),
        (0, 101, "Limit must be between 1 and 100"),
    ],
)
def test_validate_pagination_invalid(
    service,
    offset,
    limit,
    message,
):
    with pytest.raises(ValueError, match=message):
        service._validate_pagination(offset, limit)


def test_validate_pagination_success(service):
    service._validate_pagination(offset=0, limit=20)
    service._validate_pagination(offset=10, limit=100)


@pytest.mark.asyncio
async def test_create_invitation_organization_not_found(
    service,
    current_user,
    organization_role,
):
    service.organization_repository.get_by_id_for_update.return_value = None

    invitation_data = SimpleNamespace(
        email="invitee@example.com",
        role_id=organization_role.id,
    )

    with pytest.raises(
        ResourceNotFoundException,
        match="Organization not found",
    ):
        await service.create_invitation(
            current_user,
            uuid4(),
            invitation_data,
        )

    service.invitation_repository.create.assert_not_awaited()
    service.db.rollback.assert_awaited_once()


@pytest.mark.asyncio
async def test_create_invitation_inactive_organization(
    service,
    current_user,
    organization_role,
):
    organization = SimpleNamespace(
        id=uuid4(),
        is_active=False,
    )

    service.organization_repository.get_by_id_for_update.return_value = (
        organization
    )

    invitation_data = SimpleNamespace(
        email="invitee@example.com",
        role_id=organization_role.id,
    )

    with pytest.raises(
        PermissionDeniedException,
        match="Organization is inactive",
    ):
        await service.create_invitation(
            current_user,
            organization.id,
            invitation_data,
        )

    service.invitation_repository.create.assert_not_awaited()
    service.db.rollback.assert_awaited_once()


@pytest.mark.asyncio
async def test_create_invitation_requires_active_membership(
    service,
    current_user,
    active_organization,
    organization_role,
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

    invitation_data = SimpleNamespace(
        email="invitee@example.com",
        role_id=organization_role.id,
    )

    with pytest.raises(TenantIsolationException):
        await service.create_invitation(
            current_user,
            active_organization.id,
            invitation_data,
        )

    service.invitation_repository.create.assert_not_awaited()
    service.db.rollback.assert_awaited_once()


@pytest.mark.asyncio
async def test_create_invitation_rejects_non_admin(
    service,
    current_user,
    active_organization,
    organization_role,
):
    regular_membership = SimpleNamespace(
        role=SimpleNamespace(name="MEMBER"),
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

    invitation_data = SimpleNamespace(
        email="invitee@example.com",
        role_id=organization_role.id,
    )

    with pytest.raises(PermissionDeniedException):
        await service.create_invitation(
            current_user,
            active_organization.id,
            invitation_data,
        )

    service.invitation_repository.create.assert_not_awaited()
    service.db.rollback.assert_awaited_once()


@pytest.mark.asyncio
async def test_create_invitation_role_not_found(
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

    service.organization_repository.get_by_id_for_update.return_value = (
        active_organization
    )
    service.role_repository.get_by_id.return_value = None

    invitation_data = SimpleNamespace(
        email="invitee@example.com",
        role_id=uuid4(),
    )

    with pytest.raises(
        ResourceNotFoundException,
        match="Role not found",
    ):
        await service.create_invitation(
            current_user,
            active_organization.id,
            invitation_data,
        )

    service.invitation_repository.create.assert_not_awaited()
    service.db.rollback.assert_awaited_once()


@pytest.mark.asyncio
async def test_create_invitation_rejects_foreign_role(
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

    service.organization_repository.get_by_id_for_update.return_value = (
        active_organization
    )
    service.role_repository.get_by_id.return_value = foreign_role

    invitation_data = SimpleNamespace(
        email="invitee@example.com",
        role_id=foreign_role.id,
    )

    with pytest.raises(TenantIsolationException):
        await service.create_invitation(
            current_user,
            active_organization.id,
            invitation_data,
        )

    service.invitation_repository.create.assert_not_awaited()
    service.db.rollback.assert_awaited_once()


@pytest.mark.asyncio
async def test_create_invitation_rejects_inactive_role(
    service,
    current_user,
    active_organization,
    admin_membership,
):
    inactive_role = SimpleNamespace(
        id=uuid4(),
        organization_id=active_organization.id,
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

    invitation_data = SimpleNamespace(
        email="invitee@example.com",
        role_id=inactive_role.id,
    )

    with pytest.raises(
        PermissionDeniedException,
        match="inactive role",
    ):
        await service.create_invitation(
            current_user,
            active_organization.id,
            invitation_data,
        )

    service.invitation_repository.create.assert_not_awaited()
    service.db.rollback.assert_awaited_once()


@pytest.mark.asyncio
async def test_create_invitation_existing_membership(
    service,
    current_user,
    active_organization,
    admin_membership,
    organization_role,
):
    existing_user = SimpleNamespace(id=uuid4())
    existing_membership = SimpleNamespace(id=uuid4())

    setup_admin_access(
        service,
        active_organization,
        admin_membership,
    )

    service.organization_repository.get_by_id_for_update.return_value = (
        active_organization
    )
    service.role_repository.get_by_id.return_value = organization_role
    service.user_repository.get_by_email.return_value = existing_user
    service.membership_repository.get_by_user_and_organization.return_value = (
        existing_membership
    )

    invitation_data = SimpleNamespace(
        email="invitee@example.com",
        role_id=organization_role.id,
    )

    with pytest.raises(
        ResourceConflictException,
        match="already has a membership",
    ):
        await service.create_invitation(
            current_user,
            active_organization.id,
            invitation_data,
        )

    service.invitation_repository.create.assert_not_awaited()
    service.db.rollback.assert_awaited_once()


@pytest.mark.asyncio
async def test_create_invitation_replaces_pending_invitation(
    service,
    current_user,
    active_organization,
    admin_membership,
    organization_role,
    invitation,
):
    existing_invitation = SimpleNamespace(
        id=uuid4(),
        status=InvitationStatus.PENDING.value,
    )

    setup_create_invitation(
        service,
        active_organization,
        admin_membership,
        organization_role,
        invitation,
    )

    service.invitation_repository.get_pending_invitation.return_value = (
        existing_invitation
    )

    invitation_data = SimpleNamespace(
        email="invitee@example.com",
        role_id=organization_role.id,
    )

    await service.create_invitation(
        current_user,
        active_organization.id,
        invitation_data,
    )

    service.invitation_repository.update.assert_awaited_once_with(
        existing_invitation,
        {"status": InvitationStatus.REVOKED.value},
    )

    service.invitation_repository.create.assert_awaited_once()
    service.db.commit.assert_awaited_once()


@pytest.mark.asyncio
async def test_create_invitation_integrity_error(
    service,
    current_user,
    active_organization,
    admin_membership,
    organization_role,
    invitation,
):
    setup_create_invitation(
        service,
        active_organization,
        admin_membership,
        organization_role,
        invitation,
    )

    service.invitation_repository.create.side_effect = IntegrityError(
        "INSERT",
        {},
        Exception("Unique constraint violation"),
    )

    invitation_data = SimpleNamespace(
        email="invitee@example.com",
        role_id=organization_role.id,
    )

    with pytest.raises(ResourceConflictException):
        await service.create_invitation(
            current_user,
            active_organization.id,
            invitation_data,
        )

    service.db.rollback.assert_awaited_once()
    service.db.commit.assert_not_awaited()


@pytest.mark.asyncio
async def test_get_organization_invitations_success(
    service,
    current_user,
    active_organization,
    admin_membership,
    invitation,
):
    setup_admin_access(
        service,
        active_organization,
        admin_membership,
    )

    expected_invitations = [invitation]

    service.invitation_repository.get_organization_invitations.return_value = (
        expected_invitations
    )

    result = await service.get_organization_invitations(
        current_user,
        active_organization.id,
    )

    assert result == expected_invitations

    service.invitation_repository.get_organization_invitations.assert_awaited_once_with(
        organization_id=active_organization.id,
        offset=0,
        limit=20,
    )


@pytest.mark.asyncio
async def test_get_organization_invitations_requires_admin(
    service,
    current_user,
    active_organization,
):
    service.organization_repository.get_by_id.return_value = (
        active_organization
    )
    service.membership_repository.get_active_membership_with_role.return_value = (
        None
    )

    with pytest.raises(TenantIsolationException):
        await service.get_organization_invitations(
            current_user,
            active_organization.id,
        )

    service.invitation_repository.get_organization_invitations.assert_not_awaited()


@pytest.mark.asyncio
async def test_get_organization_invitations_invalid_pagination(
    service,
    current_user,
    active_organization,
):
    with pytest.raises(ValueError):
        await service.get_organization_invitations(
            current_user,
            active_organization.id,
            offset=-1,
            limit=20,
        )

    service.invitation_repository.get_organization_invitations.assert_not_awaited()


@pytest.mark.asyncio
async def test_revoke_invitation_success(
    service,
    current_user,
    active_organization,
    admin_membership,
    invitation,
):
    setup_admin_access(
        service,
        active_organization,
        admin_membership,
    )

    service.organization_repository.get_by_id_for_update.return_value = (
        active_organization
    )
    service.invitation_repository.get_by_id.return_value = invitation
    service.invitation_repository.update.return_value = invitation

    result = await service.revoke_invitation(
        current_user,
        active_organization.id,
        invitation.id,
    )

    assert result == invitation

    service.invitation_repository.update.assert_awaited_once_with(
        invitation,
        {"status": InvitationStatus.REVOKED.value},
    )

    service.db.commit.assert_awaited_once()
    service.db.rollback.assert_not_awaited()


@pytest.mark.asyncio
async def test_revoke_invitation_not_found(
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

    service.organization_repository.get_by_id_for_update.return_value = (
        active_organization
    )
    service.invitation_repository.get_by_id.return_value = None

    with pytest.raises(
        ResourceNotFoundException,
        match="Invitation not found",
    ):
        await service.revoke_invitation(
            current_user,
            active_organization.id,
            uuid4(),
        )

    service.db.rollback.assert_awaited_once()
    service.db.commit.assert_not_awaited()


@pytest.mark.asyncio
async def test_revoke_invitation_rejects_foreign_invitation(
    service,
    current_user,
    active_organization,
    admin_membership,
):
    foreign_invitation = SimpleNamespace(
        id=uuid4(),
        organization_id=uuid4(),
        status=InvitationStatus.PENDING.value,
    )

    setup_admin_access(
        service,
        active_organization,
        admin_membership,
    )

    service.organization_repository.get_by_id_for_update.return_value = (
        active_organization
    )
    service.invitation_repository.get_by_id.return_value = (
        foreign_invitation
    )

    with pytest.raises(TenantIsolationException):
        await service.revoke_invitation(
            current_user,
            active_organization.id,
            foreign_invitation.id,
        )

    service.invitation_repository.update.assert_not_awaited()
    service.db.rollback.assert_awaited_once()


@pytest.mark.asyncio
async def test_revoke_invitation_rejects_non_pending_invitation(
    service,
    current_user,
    active_organization,
    admin_membership,
):
    accepted_invitation = SimpleNamespace(
        id=uuid4(),
        organization_id=active_organization.id,
        status=InvitationStatus.ACCEPTED.value,
    )

    setup_admin_access(
        service,
        active_organization,
        admin_membership,
    )

    service.organization_repository.get_by_id_for_update.return_value = (
        active_organization
    )
    service.invitation_repository.get_by_id.return_value = (
        accepted_invitation
    )

    with pytest.raises(PermissionDeniedException):
        await service.revoke_invitation(
            current_user,
            active_organization.id,
            accepted_invitation.id,
        )

    service.invitation_repository.update.assert_not_awaited()
    service.db.rollback.assert_awaited_once()


def setup_accept_invitation(
    service,
    active_organization,
    organization_role,
    invitation,
):
    service.invitation_repository.get_by_token_hash.return_value = invitation
    service.organization_repository.get_by_id_for_update.return_value = (
        active_organization
    )
    service.role_repository.get_by_id.return_value = organization_role
    service.membership_repository.get_by_user_and_organization.return_value = (
        None
    )


@pytest.mark.asyncio
async def test_accept_invitation_success(
    service,
    active_organization,
    organization_role,
    invitation,
):
    current_user = SimpleNamespace(
        id=uuid4(),
        email=invitation.email,
        is_active=True,
    )

    setup_accept_invitation(
        service,
        active_organization,
        organization_role,
        invitation,
    )

    membership = SimpleNamespace(
        id=uuid4(),
        user_id=current_user.id,
        organization_id=active_organization.id,
        role_id=organization_role.id,
    )

    service.membership_repository.create.return_value = membership

    result = await service.accept_invitation(
        current_user,
        "raw_invitation_token",
    )

    assert result == membership

    service.membership_repository.create.assert_awaited_once_with(
        {
            "user_id": current_user.id,
            "organization_id": active_organization.id,
            "role_id": organization_role.id,
            "is_active": True,
        }
    )

    update_args = service.invitation_repository.update.await_args

    assert update_args.args[0] == invitation
    assert update_args.args[1]["status"] == InvitationStatus.ACCEPTED.value
    assert update_args.args[1]["accepted_at"] is not None

    service.db.commit.assert_awaited_once()
    service.db.rollback.assert_not_awaited()


@pytest.mark.asyncio
async def test_accept_invitation_invalid_token(
    service,
):
    service.invitation_repository.get_by_token_hash.return_value = None

    current_user = SimpleNamespace(
        id=uuid4(),
        email="invitee@example.com",
        is_active=True,
    )

    with pytest.raises(
        ResourceNotFoundException,
        match="token is invalid",
    ):
        await service.accept_invitation(
            current_user,
            "invalid_token",
        )

    service.membership_repository.create.assert_not_awaited()
    service.db.rollback.assert_awaited_once()


@pytest.mark.asyncio
async def test_accept_invitation_wrong_email(
    service,
    active_organization,
    organization_role,
    invitation,
):
    current_user = SimpleNamespace(
        id=uuid4(),
        email="another@example.com",
        is_active=True,
    )

    setup_accept_invitation(
        service,
        active_organization,
        organization_role,
        invitation,
    )

    with pytest.raises(
        PermissionDeniedException,
        match="different email",
    ):
        await service.accept_invitation(
            current_user,
            "raw_invitation_token",
        )

    service.membership_repository.create.assert_not_awaited()
    service.db.rollback.assert_awaited_once()


@pytest.mark.asyncio
async def test_accept_invitation_expired(
    service,
    active_organization,
    organization_role,
    invitation,
):
    invitation.expires_at = datetime.now(UTC) - timedelta(days=1)

    current_user = SimpleNamespace(
        id=uuid4(),
        email=invitation.email,
        is_active=True,
    )

    setup_accept_invitation(
        service,
        active_organization,
        organization_role,
        invitation,
    )

    with pytest.raises(
        PermissionDeniedException,
        match="expired",
    ):
        await service.accept_invitation(
            current_user,
            "raw_invitation_token",
        )

    service.invitation_repository.update.assert_awaited_once()

    update_args = service.invitation_repository.update.await_args

    assert update_args.args[1] == {
        "status": InvitationStatus.EXPIRED.value
    }

    service.db.commit.assert_awaited_once()
    service.db.rollback.assert_awaited_once()
    service.membership_repository.create.assert_not_awaited()


@pytest.mark.asyncio
async def test_accept_invitation_already_revoked(
    service,
    active_organization,
    invitation,
):
    invitation.status = InvitationStatus.REVOKED.value

    current_user = SimpleNamespace(
        id=uuid4(),
        email=invitation.email,
        is_active=True,
    )

    service.invitation_repository.get_by_token_hash.return_value = invitation
    service.organization_repository.get_by_id_for_update.return_value = (
        active_organization
    )

    with pytest.raises(PermissionDeniedException):
        await service.accept_invitation(
            current_user,
            "raw_invitation_token",
        )

    service.membership_repository.create.assert_not_awaited()
    service.db.rollback.assert_awaited_once()


@pytest.mark.asyncio
async def test_accept_invitation_inactive_user(
    service,
    active_organization,
    organization_role,
    invitation,
):
    current_user = SimpleNamespace(
        id=uuid4(),
        email=invitation.email,
        is_active=False,
    )

    setup_accept_invitation(
        service,
        active_organization,
        organization_role,
        invitation,
    )

    with pytest.raises(
        PermissionDeniedException,
        match="Inactive users",
    ):
        await service.accept_invitation(
            current_user,
            "raw_invitation_token",
        )

    service.membership_repository.create.assert_not_awaited()
    service.db.rollback.assert_awaited_once()


@pytest.mark.asyncio
async def test_accept_invitation_existing_membership(
    service,
    active_organization,
    organization_role,
    invitation,
):
    current_user = SimpleNamespace(
        id=uuid4(),
        email=invitation.email,
        is_active=True,
    )

    existing_membership = SimpleNamespace(id=uuid4())

    setup_accept_invitation(
        service,
        active_organization,
        organization_role,
        invitation,
    )

    service.membership_repository.get_by_user_and_organization.return_value = (
        existing_membership
    )

    with pytest.raises(
        ResourceConflictException,
        match="already have a membership",
    ):
        await service.accept_invitation(
            current_user,
            "raw_invitation_token",
        )

    service.membership_repository.create.assert_not_awaited()
    service.db.rollback.assert_awaited_once()


@pytest.mark.asyncio
async def test_accept_invitation_role_not_found(
    service,
    active_organization,
    invitation,
):
    current_user = SimpleNamespace(
        id=uuid4(),
        email=invitation.email,
        is_active=True,
    )

    service.invitation_repository.get_by_token_hash.return_value = invitation
    service.organization_repository.get_by_id_for_update.return_value = (
        active_organization
    )
    service.role_repository.get_by_id.return_value = None

    with pytest.raises(
        ResourceNotFoundException,
        match="role no longer exists",
    ):
        await service.accept_invitation(
            current_user,
            "raw_invitation_token",
        )

    service.membership_repository.create.assert_not_awaited()
    service.db.rollback.assert_awaited_once()


@pytest.mark.asyncio
async def test_accept_invitation_rejects_foreign_role(
    service,
    active_organization,
    invitation,
):
    foreign_role = SimpleNamespace(
        id=uuid4(),
        organization_id=uuid4(),
        is_active=True,
    )

    current_user = SimpleNamespace(
        id=uuid4(),
        email=invitation.email,
        is_active=True,
    )

    service.invitation_repository.get_by_token_hash.return_value = invitation
    service.organization_repository.get_by_id_for_update.return_value = (
        active_organization
    )
    service.role_repository.get_by_id.return_value = foreign_role

    with pytest.raises(TenantIsolationException):
        await service.accept_invitation(
            current_user,
            "raw_invitation_token",
        )

    service.membership_repository.create.assert_not_awaited()
    service.db.rollback.assert_awaited_once()


@pytest.mark.asyncio
async def test_accept_invitation_integrity_error(
    service,
    active_organization,
    organization_role,
    invitation,
):
    current_user = SimpleNamespace(
        id=uuid4(),
        email=invitation.email,
        is_active=True,
    )

    setup_accept_invitation(
        service,
        active_organization,
        organization_role,
        invitation,
    )

    service.membership_repository.create.side_effect = IntegrityError(
        "INSERT",
        {},
        Exception("Unique constraint violation"),
    )

    with pytest.raises(ResourceConflictException):
        await service.accept_invitation(
            current_user,
            "raw_invitation_token",
        )

    service.db.rollback.assert_awaited_once()
    service.db.commit.assert_not_awaited()
