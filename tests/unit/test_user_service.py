from unittest.mock import AsyncMock, MagicMock

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.user import User
from app.schemas.user import UserUpdate
from app.services.user import UserService


@pytest.fixture
def db():
    return AsyncMock(spec=AsyncSession)


@pytest.fixture
def user():
    return MagicMock(spec=User)


@pytest.fixture
def user_service(db):
    return UserService(db)


@pytest.mark.asyncio
async def test_get_profile_success(
    user_service,
    user,
):
    result = await user_service.get_profile(user)

    assert result is user


@pytest.mark.asyncio
async def test_update_profile_success(
    user_service,
    user,
    db,
):
    user_data = UserUpdate(full_name="Updated Name")

    user_service.user_repository.update = AsyncMock(
        return_value=user,
    )

    result = await user_service.update_profile(
        user,
        user_data,
    )

    user_service.user_repository.update.assert_awaited_once_with(
        user,
        {"full_name": "Updated Name"},
    )

    db.commit.assert_awaited_once()
    db.rollback.assert_not_awaited()

    assert result is user


@pytest.mark.asyncio
async def test_update_profile_repository_error(
    user_service,
    user,
    db,
):
    user_data = UserUpdate(full_name="Updated Name")

    user_service.user_repository.update = AsyncMock(
        side_effect=RuntimeError("Database update failed"),
    )

    with pytest.raises(
        RuntimeError,
        match="Database update failed",
    ):
        await user_service.update_profile(
            user,
            user_data,
        )

    db.rollback.assert_awaited_once()
    db.commit.assert_not_awaited()


@pytest.mark.asyncio
async def test_update_profile_commit_error(
    user_service,
    user,
    db,
):
    user_data = UserUpdate(full_name="Updated Name")

    user_service.user_repository.update = AsyncMock(
        return_value=user,
    )

    db.commit.side_effect = RuntimeError(
        "Database commit failed"
    )

    with pytest.raises(
        RuntimeError,
        match="Database commit failed",
    ):
        await user_service.update_profile(
            user,
            user_data,
        )

    db.rollback.assert_awaited_once()
    db.commit.assert_awaited_once()
