from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest
from sqlalchemy.exc import IntegrityError

from app.core.constants import UserRole
from app.core.exceptions import ResourceConflictException
from app.schemas.organization import OrganizationCreate
from app.services.organization import OrganizationService


@pytest.fixture
def mock_db():
    db = MagicMock()

    db.commit = AsyncMock()
    db.rollback = AsyncMock()
    db.flush = AsyncMock()
    db.refresh = AsyncMock()

    return db


@pytest.fixture
def current_user():
    return SimpleNamespace(
        id=uuid4(),
        full_name="Test User",
        email="test@example.com",
    )


@pytest.fixture
def organization_data():
    return OrganizationCreate(
        name="Test Organization",
        slug="test-organization",
        description="Test organization description",
    )


@pytest.mark.asyncio
async def test_create_organization_success(
    mock_db,
    current_user,
    organization_data,
):
    organization_id = uuid4()
    role_id = uuid4()

    fake_organization = SimpleNamespace(
        id=organization_id,
        name=organization_data.name,
        slug=organization_data.slug,
        description=organization_data.description,
    )

    fake_admin_role = SimpleNamespace(
        id=role_id,
        organization_id=organization_id,
    )

    organization_repository = AsyncMock()
    organization_repository.slug_exists.return_value = False
    organization_repository.create.return_value = fake_organization

    role_repository = AsyncMock()
    role_repository.create.return_value = fake_admin_role

    membership_repository = AsyncMock()

    with (
        patch(
            "app.services.organization.OrganizationRepository",
            return_value=organization_repository,
        ),
        patch(
            "app.services.organization.RoleRepository",
            return_value=role_repository,
        ),
        patch(
            "app.services.organization.MembershipRepository",
            return_value=membership_repository,
        ),
    ):
        service = OrganizationService(mock_db)

        result = await service.create_organization(
            current_user,
            organization_data,
        )

    assert result is fake_organization

    organization_repository.slug_exists.assert_awaited_once_with(
        organization_data.slug,
    )

    organization_repository.create.assert_awaited_once_with(
        {
            "name": organization_data.name,
            "slug": organization_data.slug,
            "description": organization_data.description,
        }
    )

    role_repository.create.assert_awaited_once_with(
        {
            "organization_id": organization_id,
            "name": UserRole.ORGANIZATION_ADMIN.value,
            "description": "Organization administrator",
            "is_system_role": True,
            "is_active": True,
        }
    )

    membership_repository.create.assert_awaited_once_with(
        {
            "user_id": current_user.id,
            "organization_id": organization_id,
            "role_id": role_id,
            "is_active": True,
        }
    )

    mock_db.add.assert_called_once()

    added_audit_log = mock_db.add.call_args.args[0]

    assert added_audit_log.action == "organization.created"
    assert added_audit_log.resource_type == "organization"
    assert added_audit_log.resource_id == str(organization_id)
    assert added_audit_log.organization_id == organization_id
    assert added_audit_log.actor_id == current_user.id

    mock_db.commit.assert_awaited_once()
    mock_db.rollback.assert_not_awaited()


@pytest.mark.asyncio
async def test_create_organization_duplicate_slug(
    mock_db,
    current_user,
    organization_data,
):
    organization_repository = AsyncMock()
    organization_repository.slug_exists.return_value = True

    role_repository = AsyncMock()
    membership_repository = AsyncMock()

    with (
        patch(
            "app.services.organization.OrganizationRepository",
            return_value=organization_repository,
        ),
        patch(
            "app.services.organization.RoleRepository",
            return_value=role_repository,
        ),
        patch(
            "app.services.organization.MembershipRepository",
            return_value=membership_repository,
        ),
    ):
        service = OrganizationService(mock_db)

        with pytest.raises(ResourceConflictException) as exc_info:
            await service.create_organization(
                current_user,
                organization_data,
            )

    assert exc_info.value.message == (
        "Organization slug already exists"
    )

    organization_repository.create.assert_not_awaited()
    role_repository.create.assert_not_awaited()
    membership_repository.create.assert_not_awaited()

    mock_db.commit.assert_not_awaited()
    mock_db.rollback.assert_not_awaited()


@pytest.mark.asyncio
async def test_create_organization_integrity_error(
    mock_db,
    current_user,
    organization_data,
):
    organization_repository = AsyncMock()
    organization_repository.slug_exists.return_value = False

    organization_repository.create.side_effect = IntegrityError(
        "INSERT",
        {},
        Exception("Unique constraint violation"),
    )

    with (
        patch(
            "app.services.organization.OrganizationRepository",
            return_value=organization_repository,
        ),
        patch(
            "app.services.organization.RoleRepository",
        ),
        patch(
            "app.services.organization.MembershipRepository",
        ),
    ):
        service = OrganizationService(mock_db)

        with pytest.raises(ResourceConflictException):
            await service.create_organization(
                current_user,
                organization_data,
            )

    mock_db.rollback.assert_awaited_once()
    mock_db.commit.assert_not_awaited()


@pytest.mark.asyncio
async def test_create_organization_role_error(
    mock_db,
    current_user,
    organization_data,
):
    fake_organization = SimpleNamespace(
        id=uuid4(),
        name=organization_data.name,
        slug=organization_data.slug,
    )

    organization_repository = AsyncMock()
    organization_repository.slug_exists.return_value = False
    organization_repository.create.return_value = fake_organization

    role_repository = AsyncMock()
    role_repository.create.side_effect = RuntimeError(
        "Role creation failed"
    )

    with (
        patch(
            "app.services.organization.OrganizationRepository",
            return_value=organization_repository,
        ),
        patch(
            "app.services.organization.RoleRepository",
            return_value=role_repository,
        ),
        patch(
            "app.services.organization.MembershipRepository",
        ),
    ):
        service = OrganizationService(mock_db)

        with pytest.raises(
            RuntimeError,
            match="Role creation failed",
        ):
            await service.create_organization(
                current_user,
                organization_data,
            )

    mock_db.rollback.assert_awaited_once()
    mock_db.commit.assert_not_awaited()


@pytest.mark.asyncio
async def test_create_organization_membership_error(
    mock_db,
    current_user,
    organization_data,
):
    organization_id = uuid4()

    fake_organization = SimpleNamespace(
        id=organization_id,
        name=organization_data.name,
        slug=organization_data.slug,
    )

    fake_admin_role = SimpleNamespace(
        id=uuid4(),
        organization_id=organization_id,
    )

    organization_repository = AsyncMock()
    organization_repository.slug_exists.return_value = False
    organization_repository.create.return_value = fake_organization

    role_repository = AsyncMock()
    role_repository.create.return_value = fake_admin_role

    membership_repository = AsyncMock()
    membership_repository.create.side_effect = RuntimeError(
        "Membership creation failed"
    )

    with (
        patch(
            "app.services.organization.OrganizationRepository",
            return_value=organization_repository,
        ),
        patch(
            "app.services.organization.RoleRepository",
            return_value=role_repository,
        ),
        patch(
            "app.services.organization.MembershipRepository",
            return_value=membership_repository,
        ),
    ):
        service = OrganizationService(mock_db)

        with pytest.raises(
            RuntimeError,
            match="Membership creation failed",
        ):
            await service.create_organization(
                current_user,
                organization_data,
            )

    mock_db.rollback.assert_awaited_once()
    mock_db.commit.assert_not_awaited()


@pytest.mark.asyncio
async def test_create_organization_commit_error(
    mock_db,
    current_user,
    organization_data,
):
    organization_id = uuid4()

    fake_organization = SimpleNamespace(
        id=organization_id,
        name=organization_data.name,
        slug=organization_data.slug,
    )

    fake_admin_role = SimpleNamespace(
        id=uuid4(),
        organization_id=organization_id,
    )

    organization_repository = AsyncMock()
    organization_repository.slug_exists.return_value = False
    organization_repository.create.return_value = fake_organization

    role_repository = AsyncMock()
    role_repository.create.return_value = fake_admin_role

    membership_repository = AsyncMock()

    mock_db.commit.side_effect = RuntimeError(
        "Database commit failed"
    )

    with (
        patch(
            "app.services.organization.OrganizationRepository",
            return_value=organization_repository,
        ),
        patch(
            "app.services.organization.RoleRepository",
            return_value=role_repository,
        ),
        patch(
            "app.services.organization.MembershipRepository",
            return_value=membership_repository,
        ),
    ):
        service = OrganizationService(mock_db)

        with pytest.raises(
            RuntimeError,
            match="Database commit failed",
        ):
            await service.create_organization(
                current_user,
                organization_data,
            )

    mock_db.commit.assert_awaited_once()
    mock_db.rollback.assert_awaited_once()
