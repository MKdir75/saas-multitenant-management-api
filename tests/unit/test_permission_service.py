from unittest.mock import AsyncMock, MagicMock

import pytest
from sqlalchemy.exc import IntegrityError

from app.core.exceptions import (
    PermissionDeniedException,
    ResourceConflictException,
)
from app.models.permission import Permission
from app.models.user import User
from app.schemas.permission import PermissionCreate
from app.services.permission import PermissionService


@pytest.fixture
def db_session() -> AsyncMock:
    return AsyncMock()


@pytest.fixture
def permission_repository(monkeypatch) -> MagicMock:
    repository = MagicMock()
    repository.get_by_name = AsyncMock(return_value=None)
    repository.get_by_resource_and_action = AsyncMock(
        return_value=None
    )
    repository.create = AsyncMock()
    repository.get_all_permissions = AsyncMock(return_value=[])

    monkeypatch.setattr(
        "app.services.permission.PermissionRepository",
        lambda db: repository,
    )

    return repository


@pytest.fixture
def permission_service(
    db_session: AsyncMock,
    permission_repository: MagicMock,
) -> PermissionService:
    return PermissionService(db_session)


@pytest.fixture
def super_admin() -> User:
    return User(
        full_name="Super Admin",
        email="admin@example.com",
        hashed_password="hashed_password",
        is_super_admin=True,
    )


@pytest.fixture
def regular_user() -> User:
    return User(
        full_name="Regular User",
        email="user@example.com",
        hashed_password="hashed_password",
        is_super_admin=False,
    )


@pytest.fixture
def permission_data() -> PermissionCreate:
    return PermissionCreate(
        name="users.create",
        resource="users",
        action="create",
        description="Create users",
    )


@pytest.mark.asyncio
async def test_create_permission_success(
    permission_service: PermissionService,
    permission_repository: MagicMock,
    db_session: AsyncMock,
    super_admin: User,
    permission_data: PermissionCreate,
) -> None:
    expected_permission = MagicMock(spec=Permission)

    permission_repository.create.return_value = expected_permission

    result = await permission_service.create_permission(
        current_user=super_admin,
        permission_data=permission_data,
    )

    assert result is expected_permission

    permission_repository.get_by_name.assert_awaited_once_with(
        "users.create"
    )

    permission_repository.get_by_resource_and_action.assert_awaited_once_with(
        resource="users",
        action="create",
    )

    permission_repository.create.assert_awaited_once_with(
        {
            "name": "users.create",
            "resource": "users",
            "action": "create",
            "description": "Create users",
            "is_system_permission": True,
        }
    )

    db_session.commit.assert_awaited_once()


@pytest.mark.asyncio
async def test_create_duplicate_permission_name(
    permission_service: PermissionService,
    permission_repository: MagicMock,
    db_session: AsyncMock,
    super_admin: User,
    permission_data: PermissionCreate,
) -> None:
    permission_repository.get_by_name.return_value = MagicMock(
        spec=Permission
    )

    with pytest.raises(ResourceConflictException):
        await permission_service.create_permission(
            current_user=super_admin,
            permission_data=permission_data,
        )

    permission_repository.create.assert_not_awaited()
    db_session.commit.assert_not_awaited()
    db_session.rollback.assert_awaited_once()


@pytest.mark.asyncio
async def test_create_duplicate_resource_action(
    permission_service: PermissionService,
    permission_repository: MagicMock,
    db_session: AsyncMock,
    super_admin: User,
    permission_data: PermissionCreate,
) -> None:
    permission_repository.get_by_resource_and_action.return_value = (
        MagicMock(spec=Permission)
    )

    with pytest.raises(ResourceConflictException):
        await permission_service.create_permission(
            current_user=super_admin,
            permission_data=permission_data,
        )

    permission_repository.create.assert_not_awaited()
    db_session.commit.assert_not_awaited()
    db_session.rollback.assert_awaited_once()


@pytest.mark.asyncio
async def test_regular_user_cannot_create_permission(
    permission_service: PermissionService,
    permission_repository: MagicMock,
    db_session: AsyncMock,
    regular_user: User,
    permission_data: PermissionCreate,
) -> None:
    with pytest.raises(PermissionDeniedException):
        await permission_service.create_permission(
            current_user=regular_user,
            permission_data=permission_data,
        )

    permission_repository.create.assert_not_awaited()
    db_session.commit.assert_not_awaited()
    db_session.rollback.assert_not_awaited()


@pytest.mark.asyncio
async def test_create_permission_handles_integrity_error(
    permission_service: PermissionService,
    permission_repository: MagicMock,
    db_session: AsyncMock,
    super_admin: User,
    permission_data: PermissionCreate,
) -> None:
    permission_repository.create.side_effect = IntegrityError(
        "INSERT",
        {},
        Exception("Database constraint violation"),
    )

    with pytest.raises(ResourceConflictException):
        await permission_service.create_permission(
            current_user=super_admin,
            permission_data=permission_data,
        )

    db_session.rollback.assert_awaited_once()
    db_session.commit.assert_not_awaited()


@pytest.mark.asyncio
async def test_create_permission_rolls_back_on_unexpected_error(
    permission_service: PermissionService,
    permission_repository: MagicMock,
    db_session: AsyncMock,
    super_admin: User,
    permission_data: PermissionCreate,
) -> None:
    permission_repository.create.side_effect = RuntimeError(
        "Unexpected database error"
    )

    with pytest.raises(RuntimeError):
        await permission_service.create_permission(
            current_user=super_admin,
            permission_data=permission_data,
        )

    db_session.rollback.assert_awaited_once()
    db_session.commit.assert_not_awaited()


@pytest.mark.asyncio
async def test_get_all_permissions_success(
    permission_service: PermissionService,
    permission_repository: MagicMock,
    super_admin: User,
) -> None:
    expected_permissions = [
        MagicMock(spec=Permission),
        MagicMock(spec=Permission),
    ]

    permission_repository.get_all_permissions.return_value = (
        expected_permissions
    )

    result = await permission_service.get_all_permissions(
        current_user=super_admin,
        offset=0,
        limit=20,
    )

    assert result == expected_permissions

    permission_repository.get_all_permissions.assert_awaited_once_with(
        offset=0,
        limit=20,
    )


@pytest.mark.asyncio
async def test_get_all_permissions_rejects_negative_offset(
    permission_service: PermissionService,
    permission_repository: MagicMock,
    super_admin: User,
) -> None:
    with pytest.raises(ValueError, match="Offset cannot be negative"):
        await permission_service.get_all_permissions(
            current_user=super_admin,
            offset=-1,
            limit=20,
        )

    permission_repository.get_all_permissions.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("limit", [0, 101, -1])
async def test_get_all_permissions_rejects_invalid_limit(
    permission_service: PermissionService,
    permission_repository: MagicMock,
    super_admin: User,
    limit: int,
) -> None:
    with pytest.raises(ValueError, match="Limit must be between"):
        await permission_service.get_all_permissions(
            current_user=super_admin,
            offset=0,
            limit=limit,
        )

    permission_repository.get_all_permissions.assert_not_awaited()


@pytest.mark.asyncio
async def test_regular_user_cannot_get_all_permissions(
    permission_service: PermissionService,
    permission_repository: MagicMock,
    regular_user: User,
) -> None:
    with pytest.raises(PermissionDeniedException):
        await permission_service.get_all_permissions(
            current_user=regular_user,
        )

    permission_repository.get_all_permissions.assert_not_awaited()
