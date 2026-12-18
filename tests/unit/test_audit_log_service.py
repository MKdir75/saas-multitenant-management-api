from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest

from app.core.exceptions import (
    PermissionDeniedException,
    ResourceNotFoundException,
    TenantIsolationException,
)
from app.schemas.audit_log import AuditLogResponse
from app.services.audit_log import AuditLogService


@pytest.fixture
def db():
    return MagicMock()


@pytest.fixture
def service(db):
    return AuditLogService(db)


@pytest.fixture
def current_user():
    return SimpleNamespace(id=uuid4())


@pytest.fixture
def organization():
    return SimpleNamespace(
        id=uuid4(),
        is_active=True,
    )


@pytest.fixture
def admin_membership():
    return SimpleNamespace(
        role=SimpleNamespace(name="ORGANIZATION_ADMIN"),
    )


@pytest.fixture
def audit_log():
    return SimpleNamespace(
        id=uuid4(),
        actor_id=uuid4(),
        organization_id=uuid4(),
        action="organization.created",
        resource_type="organization",
        resource_id=str(uuid4()),
        details={"name": "Test Organization"},
        ip_address=None,
        user_agent=None,
        created_at=None,
    )


# ---------------------------------------------------------------------
# record_event
# ---------------------------------------------------------------------


@pytest.mark.asyncio
async def test_record_event_success(service, current_user, organization):
    expected_log = SimpleNamespace(id=uuid4())

    service.audit_log_repository.record_event = AsyncMock(
        return_value=expected_log,
    )

    result = await service.record_event(
        actor_id=current_user.id,
        organization_id=organization.id,
        action="organization.created",
        resource_type="organization",
        resource_id=str(organization.id),
        details={"name": "Test Organization"},
    )

    assert result is expected_log

    service.audit_log_repository.record_event.assert_awaited_once_with(
        actor_id=current_user.id,
        organization_id=organization.id,
        action="organization.created",
        resource_type="organization",
        resource_id=str(organization.id),
        details={"name": "Test Organization"},
        ip_address=None,
        user_agent=None,
    )


@pytest.mark.asyncio
async def test_record_event_with_request_metadata(
    service,
    current_user,
    organization,
):
    expected_log = SimpleNamespace(id=uuid4())

    service.audit_log_repository.record_event = AsyncMock(
        return_value=expected_log,
    )

    result = await service.record_event(
        actor_id=current_user.id,
        organization_id=organization.id,
        action="organization.updated",
        resource_type="organization",
        ip_address="127.0.0.1",
        user_agent="pytest-client",
    )

    assert result is expected_log

    service.audit_log_repository.record_event.assert_awaited_once_with(
        actor_id=current_user.id,
        organization_id=organization.id,
        action="organization.updated",
        resource_type="organization",
        resource_id=None,
        details=None,
        ip_address="127.0.0.1",
        user_agent="pytest-client",
    )


@pytest.mark.asyncio
async def test_record_event_repository_error(
    service,
    current_user,
    organization,
):
    service.audit_log_repository.record_event = AsyncMock(
        side_effect=RuntimeError("Database error"),
    )

    with pytest.raises(RuntimeError, match="Database error"):
        await service.record_event(
            actor_id=current_user.id,
            organization_id=organization.id,
            action="organization.created",
            resource_type="organization",
        )


# ---------------------------------------------------------------------
# Pagination validation
# ---------------------------------------------------------------------


def test_validate_pagination_success(service):
    service._validate_pagination(
        offset=0,
        limit=20,
    )


@pytest.mark.parametrize(
    ("offset", "limit"),
    [
        (-1, 20),
        (-10, 10),
    ],
)
def test_validate_pagination_invalid_offset(
    service,
    offset,
    limit,
):
    with pytest.raises(
        ValueError,
        match="Offset cannot be negative",
    ):
        service._validate_pagination(
            offset=offset,
            limit=limit,
        )


@pytest.mark.parametrize(
    ("offset", "limit"),
    [
        (0, 0),
        (0, 101),
    ],
)
def test_validate_pagination_invalid_limit(
    service,
    offset,
    limit,
):
    with pytest.raises(
        ValueError,
        match="Limit must be between",
    ):
        service._validate_pagination(
            offset=offset,
            limit=limit,
        )


# ---------------------------------------------------------------------
# Organization admin authorization
# ---------------------------------------------------------------------


@pytest.mark.asyncio
async def test_require_organization_admin_success(
    service,
    current_user,
    organization,
    admin_membership,
):
    service.organization_repository.get_by_id = AsyncMock(
        return_value=organization,
    )
    service.membership_repository.get_active_membership_with_role = (
        AsyncMock(return_value=admin_membership)
    )

    await service._require_organization_admin(
        user_id=current_user.id,
        organization_id=organization.id,
    )

    service.organization_repository.get_by_id.assert_awaited_once_with(
        organization.id,
    )

    service.membership_repository.get_active_membership_with_role.assert_awaited_once_with(
        user_id=current_user.id,
        organization_id=organization.id,
    )


@pytest.mark.asyncio
async def test_require_organization_admin_organization_not_found(
    service,
    current_user,
):
    organization_id = uuid4()

    service.organization_repository.get_by_id = AsyncMock(
        return_value=None,
    )
    service.membership_repository.get_active_membership_with_role = (
        AsyncMock()
    )

    with pytest.raises(ResourceNotFoundException):
        await service._require_organization_admin(
            user_id=current_user.id,
            organization_id=organization_id,
        )

    service.membership_repository.get_active_membership_with_role.assert_not_awaited()


@pytest.mark.asyncio
async def test_require_organization_admin_inactive_organization(
    service,
    current_user,
):
    organization = SimpleNamespace(
        id=uuid4(),
        is_active=False,
    )

    service.organization_repository.get_by_id = AsyncMock(
        return_value=organization,
    )
    service.membership_repository.get_active_membership_with_role = (
        AsyncMock()
    )

    with pytest.raises(PermissionDeniedException):
        await service._require_organization_admin(
            user_id=current_user.id,
            organization_id=organization.id,
        )

    service.membership_repository.get_active_membership_with_role.assert_not_awaited()


@pytest.mark.asyncio
async def test_require_organization_admin_non_member(
    service,
    current_user,
    organization,
):
    service.organization_repository.get_by_id = AsyncMock(
        return_value=organization,
    )
    service.membership_repository.get_active_membership_with_role = (
        AsyncMock(return_value=None)
    )

    with pytest.raises(TenantIsolationException):
        await service._require_organization_admin(
            user_id=current_user.id,
            organization_id=organization.id,
        )


@pytest.mark.asyncio
async def test_require_organization_admin_member_without_admin_role(
    service,
    current_user,
    organization,
):
    member = SimpleNamespace(
        role=SimpleNamespace(name="MEMBER"),
    )

    service.organization_repository.get_by_id = AsyncMock(
        return_value=organization,
    )
    service.membership_repository.get_active_membership_with_role = (
        AsyncMock(return_value=member)
    )

    with pytest.raises(PermissionDeniedException):
        await service._require_organization_admin(
            user_id=current_user.id,
            organization_id=organization.id,
        )


# ---------------------------------------------------------------------
# get_organization_logs
# ---------------------------------------------------------------------


@pytest.mark.asyncio
async def test_get_organization_logs_success(
    service,
    current_user,
    organization,
    admin_membership,
    audit_log,
):
    expected_response = SimpleNamespace(
        action="organization.created",
        resource_type="organization",
    )

    service.organization_repository.get_by_id = AsyncMock(
        return_value=organization,
    )
    service.membership_repository.get_active_membership_with_role = (
        AsyncMock(return_value=admin_membership)
    )
    service.audit_log_repository.get_organization_logs = AsyncMock(
        return_value=[audit_log],
    )

    with patch.object(
        AuditLogResponse,
        "model_validate",
        return_value=expected_response,
    ) as model_validate_mock:
        result = await service.get_organization_logs(
            current_user=current_user,
            organization_id=organization.id,
            offset=0,
            limit=20,
        )

    assert result == [expected_response]

    service.audit_log_repository.get_organization_logs.assert_awaited_once_with(
        organization_id=organization.id,
        offset=0,
        limit=20,
    )

    model_validate_mock.assert_called_once_with(audit_log)


@pytest.mark.asyncio
async def test_get_organization_logs_invalid_pagination(
    service,
    current_user,
    organization,
):
    service.organization_repository.get_by_id = AsyncMock()
    service.audit_log_repository.get_organization_logs = AsyncMock()

    with pytest.raises(
        ValueError,
        match="Offset cannot be negative",
    ):
        await service.get_organization_logs(
            current_user=current_user,
            organization_id=organization.id,
            offset=-1,
            limit=20,
        )

    service.organization_repository.get_by_id.assert_not_awaited()
    service.audit_log_repository.get_organization_logs.assert_not_awaited()


@pytest.mark.asyncio
async def test_get_organization_logs_repository_error(
    service,
    current_user,
    organization,
    admin_membership,
):
    service.organization_repository.get_by_id = AsyncMock(
        return_value=organization,
    )
    service.membership_repository.get_active_membership_with_role = (
        AsyncMock(return_value=admin_membership)
    )
    service.audit_log_repository.get_organization_logs = AsyncMock(
        side_effect=RuntimeError("Database error"),
    )

    with pytest.raises(RuntimeError, match="Database error"):
        await service.get_organization_logs(
            current_user=current_user,
            organization_id=organization.id,
            offset=0,
            limit=20,
        )
