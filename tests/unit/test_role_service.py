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
from app.schemas.role import RoleCreate, RoleUpdate
from app.services.role import RoleService


@pytest.fixture
def service():
    db = AsyncMock()
    role_service = RoleService(db)

    role_service.role_repository = AsyncMock()
    role_service.organization_repository = AsyncMock()
    role_service.membership_repository = AsyncMock()

    return role_service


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
def role_data():
    return RoleCreate(
        name="manager",
        description="Organization manager",
    )


@pytest.mark.asyncio
async def test_create_role_success(
    service,
    current_user,
    active_organization,
    admin_membership,
    role_data,
):
    organization_id = active_organization.id

    fake_role = SimpleNamespace(
        id=uuid4(),
        organization_id=organization_id,
        name="MANAGER",
        description=role_data.description,
        is_system_role=False,
        is_active=True,
    )

    service.organization_repository.get_by_id_for_update.return_value = (
        active_organization
    )
    service.organization_repository.get_by_id.return_value = (
        active_organization
    )
    service.membership_repository.get_active_membership_with_role.return_value = (
        admin_membership
    )
    service.role_repository.get_by_name.return_value = None
    service.role_repository.create.return_value = fake_role

    result = await service.create_role(
        current_user,
        organization_id,
        role_data,
    )

    assert result is fake_role

    service.role_repository.get_by_name.assert_awaited_once_with(
        name="MANAGER",
        organization_id=organization_id,
    )

    service.role_repository.create.assert_awaited_once_with(
        {
            "organization_id": organization_id,
            "name": "MANAGER",
            "description": role_data.description,
            "is_system_role": False,
            "is_active": True,
        }
    )

    service.db.commit.assert_awaited_once()
    service.db.rollback.assert_not_awaited()


@pytest.mark.asyncio
async def test_create_role_duplicate_name(
    service,
    current_user,
    active_organization,
    admin_membership,
    role_data,
):
    organization_id = active_organization.id

    service.organization_repository.get_by_id_for_update.return_value = (
        active_organization
    )
    service.organization_repository.get_by_id.return_value = (
        active_organization
    )
    service.membership_repository.get_active_membership_with_role.return_value = (
        admin_membership
    )
    service.role_repository.get_by_name.return_value = (
        SimpleNamespace(id=uuid4())
    )

    with pytest.raises(
        ResourceConflictException,
        match="Role name already exists",
    ):
        await service.create_role(
            current_user,
            organization_id,
            role_data,
        )

    service.role_repository.create.assert_not_awaited()
    service.db.commit.assert_not_awaited()
    service.db.rollback.assert_awaited_once()


@pytest.mark.asyncio
async def test_create_role_organization_not_found(
    service,
    current_user,
    role_data,
):
    organization_id = uuid4()

    service.organization_repository.get_by_id_for_update.return_value = None

    with pytest.raises(
        ResourceNotFoundException,
        match="Organization not found",
    ):
        await service.create_role(
            current_user,
            organization_id,
            role_data,
        )

    service.role_repository.create.assert_not_awaited()
    service.db.rollback.assert_awaited_once()


@pytest.mark.asyncio
async def test_create_role_inactive_organization(
    service,
    current_user,
    role_data,
):
    organization_id = uuid4()

    inactive_organization = SimpleNamespace(
        id=organization_id,
        is_active=False,
    )

    service.organization_repository.get_by_id_for_update.return_value = (
        inactive_organization
    )

    with pytest.raises(
        PermissionDeniedException,
        match="Organization is inactive",
    ):
        await service.create_role(
            current_user,
            organization_id,
            role_data,
        )

    service.role_repository.create.assert_not_awaited()
    service.db.rollback.assert_awaited_once()


@pytest.mark.asyncio
async def test_create_role_requires_active_membership(
    service,
    current_user,
    active_organization,
    role_data,
):
    organization_id = active_organization.id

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
        await service.create_role(
            current_user,
            organization_id,
            role_data,
        )

    service.role_repository.create.assert_not_awaited()
    service.db.rollback.assert_awaited_once()


@pytest.mark.asyncio
async def test_create_role_rejects_non_admin(
    service,
    current_user,
    active_organization,
    role_data,
):
    organization_id = active_organization.id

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
        await service.create_role(
            current_user,
            organization_id,
            role_data,
        )

    service.role_repository.create.assert_not_awaited()
    service.db.rollback.assert_awaited_once()


@pytest.mark.asyncio
async def test_create_role_rejects_custom_role_impersonating_admin(
    service,
    current_user,
    active_organization,
    role_data,
):
    organization_id = active_organization.id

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
        await service.create_role(
            current_user,
            organization_id,
            role_data,
        )

    service.role_repository.create.assert_not_awaited()
    service.db.rollback.assert_awaited_once()


@pytest.mark.asyncio
async def test_create_role_integrity_error(
    service,
    current_user,
    active_organization,
    admin_membership,
    role_data,
):
    organization_id = active_organization.id

    service.organization_repository.get_by_id_for_update.return_value = (
        active_organization
    )
    service.organization_repository.get_by_id.return_value = (
        active_organization
    )
    service.membership_repository.get_active_membership_with_role.return_value = (
        admin_membership
    )
    service.role_repository.get_by_name.return_value = None
    service.role_repository.create.side_effect = IntegrityError(
        "INSERT",
        {},
        Exception("Unique constraint violation"),
    )

    with pytest.raises(ResourceConflictException):
        await service.create_role(
            current_user,
            organization_id,
            role_data,
        )

    service.db.rollback.assert_awaited_once()
    service.db.commit.assert_not_awaited()


@pytest.mark.asyncio
async def test_create_role_super_admin_bypass(
    service,
    active_organization,
    role_data,
):
    super_admin = SimpleNamespace(
        id=uuid4(),
        is_super_admin=True,
    )

    organization_id = active_organization.id

    fake_role = SimpleNamespace(
        id=uuid4(),
        organization_id=organization_id,
        name="MANAGER",
        description=role_data.description,
        is_system_role=False,
        is_active=True,
    )

    service.organization_repository.get_by_id_for_update.return_value = (
        active_organization
    )
    service.role_repository.get_by_name.return_value = None
    service.role_repository.create.return_value = fake_role

    result = await service.create_role(
        super_admin,
        organization_id,
        role_data,
    )

    assert result is fake_role

    service.membership_repository.get_active_membership_with_role.assert_not_awaited()
    service.db.commit.assert_awaited_once()


@pytest.mark.asyncio
async def test_get_organization_roles_success(
    service,
    current_user,
    active_organization,
    admin_membership,
):
    organization_id = active_organization.id

    expected_roles = [
        SimpleNamespace(id=uuid4(), name="ORGANIZATION_ADMIN"),
        SimpleNamespace(id=uuid4(), name="MANAGER"),
    ]

    service.organization_repository.get_by_id.return_value = (
        active_organization
    )
    service.membership_repository.get_active_membership_with_role.return_value = (
        admin_membership
    )
    service.role_repository.get_organization_roles.return_value = (
        expected_roles
    )

    result = await service.get_organization_roles(
        current_user,
        organization_id,
    )

    assert result == expected_roles

    service.role_repository.get_organization_roles.assert_awaited_once_with(
        organization_id=organization_id,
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
def test_validate_pagination(
    service,
    offset,
    limit,
    message,
):
    with pytest.raises(ValueError, match=message):
        service._validate_pagination(offset, limit)


@pytest.mark.asyncio
async def test_update_role_success(
    service,
    current_user,
    active_organization,
    admin_membership,
):
    organization_id = active_organization.id
    role_id = uuid4()

    existing_role = SimpleNamespace(
        id=role_id,
        organization_id=organization_id,
        name="MANAGER",
        description="Old description",
        is_system_role=False,
    )

    update_data = RoleUpdate(
        name="team_lead",
        description="Team leader",
    )

    service.organization_repository.get_by_id_for_update.return_value = (
        active_organization
    )
    service.organization_repository.get_by_id.return_value = (
        active_organization
    )
    service.membership_repository.get_active_membership_with_role.return_value = (
        admin_membership
    )
    service.role_repository.get_by_id.return_value = existing_role
    service.role_repository.get_by_name.return_value = None
    service.role_repository.update.return_value = existing_role

    result = await service.update_role(
        current_user,
        organization_id,
        role_id,
        update_data,
    )

    assert result is existing_role

    service.role_repository.update.assert_awaited_once_with(
        existing_role,
        {
            "name": "TEAM_LEAD",
            "description": "Team leader",
        },
    )

    service.db.commit.assert_awaited_once()
    service.db.rollback.assert_not_awaited()


@pytest.mark.asyncio
async def test_update_role_not_found(
    service,
    current_user,
    active_organization,
    admin_membership,
):
    organization_id = active_organization.id

    service.organization_repository.get_by_id_for_update.return_value = (
        active_organization
    )
    service.organization_repository.get_by_id.return_value = (
        active_organization
    )
    service.membership_repository.get_active_membership_with_role.return_value = (
        admin_membership
    )
    service.role_repository.get_by_id.return_value = None

    with pytest.raises(
        ResourceNotFoundException,
        match="Role not found",
    ):
        await service.update_role(
            current_user,
            organization_id,
            uuid4(),
            RoleUpdate(name="NEW_ROLE"),
        )

    service.role_repository.update.assert_not_awaited()
    service.db.rollback.assert_awaited_once()


@pytest.mark.asyncio
async def test_update_role_rejects_foreign_organization_role(
    service,
    current_user,
    active_organization,
    admin_membership,
):
    organization_id = active_organization.id

    foreign_role = SimpleNamespace(
        id=uuid4(),
        organization_id=uuid4(),
        is_system_role=False,
    )

    service.organization_repository.get_by_id_for_update.return_value = (
        active_organization
    )
    service.organization_repository.get_by_id.return_value = (
        active_organization
    )
    service.membership_repository.get_active_membership_with_role.return_value = (
        admin_membership
    )
    service.role_repository.get_by_id.return_value = foreign_role

    with pytest.raises(TenantIsolationException):
        await service.update_role(
            current_user,
            organization_id,
            foreign_role.id,
            RoleUpdate(name="NEW_ROLE"),
        )

    service.role_repository.update.assert_not_awaited()
    service.db.rollback.assert_awaited_once()


@pytest.mark.asyncio
async def test_update_role_rejects_system_role(
    service,
    current_user,
    active_organization,
    admin_membership,
):
    organization_id = active_organization.id

    system_role = SimpleNamespace(
        id=uuid4(),
        organization_id=organization_id,
        is_system_role=True,
    )

    service.organization_repository.get_by_id_for_update.return_value = (
        active_organization
    )
    service.organization_repository.get_by_id.return_value = (
        active_organization
    )
    service.membership_repository.get_active_membership_with_role.return_value = (
        admin_membership
    )
    service.role_repository.get_by_id.return_value = system_role

    with pytest.raises(
        PermissionDeniedException,
        match="System roles cannot be modified",
    ):
        await service.update_role(
            current_user,
            organization_id,
            system_role.id,
            RoleUpdate(name="NEW_ROLE"),
        )

    service.role_repository.update.assert_not_awaited()
    service.db.rollback.assert_awaited_once()


@pytest.mark.asyncio
async def test_update_role_duplicate_name(
    service,
    current_user,
    active_organization,
    admin_membership,
):
    organization_id = active_organization.id

    existing_role = SimpleNamespace(
        id=uuid4(),
        organization_id=organization_id,
        is_system_role=False,
    )

    duplicate_role = SimpleNamespace(id=uuid4())

    service.organization_repository.get_by_id_for_update.return_value = (
        active_organization
    )
    service.organization_repository.get_by_id.return_value = (
        active_organization
    )
    service.membership_repository.get_active_membership_with_role.return_value = (
        admin_membership
    )
    service.role_repository.get_by_id.return_value = existing_role
    service.role_repository.get_by_name.return_value = duplicate_role

    with pytest.raises(
        ResourceConflictException,
        match="Role name already exists",
    ):
        await service.update_role(
            current_user,
            organization_id,
            existing_role.id,
            RoleUpdate(name="MANAGER"),
        )

    service.role_repository.update.assert_not_awaited()
    service.db.rollback.assert_awaited_once()


@pytest.mark.asyncio
async def test_update_role_commit_error_rolls_back(
    service,
    current_user,
    active_organization,
    admin_membership,
):
    organization_id = active_organization.id

    existing_role = SimpleNamespace(
        id=uuid4(),
        organization_id=organization_id,
        is_system_role=False,
    )

    service.organization_repository.get_by_id_for_update.return_value = (
        active_organization
    )
    service.organization_repository.get_by_id.return_value = (
        active_organization
    )
    service.membership_repository.get_active_membership_with_role.return_value = (
        admin_membership
    )
    service.role_repository.get_by_id.return_value = existing_role
    service.role_repository.update.return_value = existing_role
    service.db.commit.side_effect = RuntimeError(
        "Database commit failed"
    )

    with pytest.raises(
        RuntimeError,
        match="Database commit failed",
    ):
        await service.update_role(
            current_user,
            organization_id,
            existing_role.id,
            RoleUpdate(description="Updated description"),
        )

    service.db.commit.assert_awaited_once()
    service.db.rollback.assert_awaited_once()
