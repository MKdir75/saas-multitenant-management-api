import hashlib
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import pytest
from sqlalchemy.exc import IntegrityError

from app.core.exceptions import (
    AuthenticationException,
    InactiveUserException,
    InvalidCredentialsException,
    ResourceConflictException,
)
from app.schemas.user import LoginRequest, UserCreate
from app.services.auth import AuthService


@pytest.fixture
def mock_db():
    return AsyncMock()


@pytest.fixture
def user_data():
    return UserCreate(
        full_name="Test User",
        email="test@example.com",
        password="StrongPassword123!",
    )


@pytest.fixture
def login_data():
    return LoginRequest(
        email="test@example.com",
        password="StrongPassword123!",
    )


# ============================================================
# REGISTRATION UNIT TESTS
# ============================================================


@pytest.mark.asyncio
async def test_register_user_success(mock_db, user_data):
    fake_user = SimpleNamespace(
        id=uuid4(),
        full_name=user_data.full_name,
        email=str(user_data.email),
        hashed_password="hashed_password",
    )

    mock_repository = AsyncMock()
    mock_repository.get_by_email.return_value = None
    mock_repository.create.return_value = fake_user

    with (
        patch(
            "app.services.auth.UserRepository",
            return_value=mock_repository,
        ),
        patch(
            "app.services.auth.hash_password",
            return_value="hashed_password",
        ) as mock_hash,
    ):
        service = AuthService(mock_db)

        result = await service.register_user(user_data)

    assert result is fake_user

    mock_repository.get_by_email.assert_awaited_once_with(
        str(user_data.email)
    )
    mock_hash.assert_called_once_with(user_data.password)

    mock_repository.create.assert_awaited_once_with(
        {
            "full_name": user_data.full_name,
            "email": str(user_data.email),
            "hashed_password": "hashed_password",
        }
    )

    mock_db.commit.assert_awaited_once()


@pytest.mark.asyncio
async def test_register_user_duplicate_email(
    mock_db,
    user_data,
):
    mock_repository = AsyncMock()
    mock_repository.get_by_email.return_value = SimpleNamespace(
        email=str(user_data.email)
    )

    with patch(
        "app.services.auth.UserRepository",
        return_value=mock_repository,
    ):
        service = AuthService(mock_db)

        with pytest.raises(ResourceConflictException) as exc_info:
            await service.register_user(user_data)

    assert exc_info.value.message == "Email is already registered"

    mock_repository.create.assert_not_awaited()
    mock_db.commit.assert_not_awaited()


@pytest.mark.asyncio
async def test_register_user_integrity_error(
    mock_db,
    user_data,
):
    mock_repository = AsyncMock()
    mock_repository.get_by_email.return_value = None

    mock_repository.create.side_effect = IntegrityError(
        "INSERT",
        {},
        Exception("Unique constraint violation"),
    )

    with (
        patch(
            "app.services.auth.UserRepository",
            return_value=mock_repository,
        ),
        patch(
            "app.services.auth.hash_password",
            return_value="hashed_password",
        ),
    ):
        service = AuthService(mock_db)

        with pytest.raises(ResourceConflictException):
            await service.register_user(user_data)

    mock_db.rollback.assert_awaited_once()
    mock_db.commit.assert_not_awaited()


@pytest.mark.asyncio
async def test_register_user_unexpected_error(
    mock_db,
    user_data,
):
    mock_repository = AsyncMock()
    mock_repository.get_by_email.return_value = None
    mock_repository.create.side_effect = RuntimeError(
        "Unexpected database error"
    )

    with (
        patch(
            "app.services.auth.UserRepository",
            return_value=mock_repository,
        ),
        patch(
            "app.services.auth.hash_password",
            return_value="hashed_password",
        ),
    ):
        service = AuthService(mock_db)

        with pytest.raises(
            RuntimeError,
            match="Unexpected database error",
        ):
            await service.register_user(user_data)

    mock_db.rollback.assert_awaited_once()
    mock_db.commit.assert_not_awaited()


# ============================================================
# LOGIN UNIT TESTS
# ============================================================


@pytest.mark.asyncio
async def test_login_user_success(mock_db, login_data):
    fake_user = SimpleNamespace(
        id=uuid4(),
        hashed_password="hashed_password",
        is_active=True,
    )

    user_repository = AsyncMock()
    user_repository.get_by_email.return_value = fake_user

    refresh_repository = AsyncMock()

    token_payload = {
        "jti": "test-jti",
        "exp": int(
            (datetime.now(UTC) + timedelta(days=7)).timestamp()
        ),
    }

    with (
        patch(
            "app.services.auth.UserRepository",
            return_value=user_repository,
        ),
        patch(
            "app.services.auth.RefreshTokenRepository",
            return_value=refresh_repository,
        ),
        patch(
            "app.services.auth.verify_password",
            return_value=True,
        ) as mock_verify,
        patch(
            "app.services.auth.create_access_token",
            return_value="access-token",
        ),
        patch(
            "app.services.auth.create_refresh_token",
            return_value="refresh-token",
        ),
        patch(
            "app.services.auth.decode_token",
            return_value=token_payload,
        ),
    ):
        service = AuthService(mock_db)

        result = await service.login_user(login_data)

    assert result.access_token == "access-token"
    assert result.refresh_token == "refresh-token"
    assert result.token_type == "bearer"
    assert result.expires_in > 0

    mock_verify.assert_called_once_with(
        login_data.password,
        fake_user.hashed_password,
    )

    expected_hash = hashlib.sha256(
        b"refresh-token"
    ).hexdigest()

    refresh_repository.create.assert_awaited_once()

    saved_data = refresh_repository.create.await_args.args[0]

    assert saved_data["user_id"] == fake_user.id
    assert saved_data["jti"] == "test-jti"
    assert saved_data["token_hash"] == expected_hash
    assert saved_data["token_hash"] != "refresh-token"

    mock_db.commit.assert_awaited_once()


@pytest.mark.asyncio
async def test_login_user_invalid_password(
    mock_db,
    login_data,
):
    fake_user = SimpleNamespace(
        id=uuid4(),
        hashed_password="hashed_password",
        is_active=True,
    )

    user_repository = AsyncMock()
    user_repository.get_by_email.return_value = fake_user

    with (
        patch(
            "app.services.auth.UserRepository",
            return_value=user_repository,
        ),
        patch("app.services.auth.RefreshTokenRepository"),
        patch(
            "app.services.auth.verify_password",
            return_value=False,
        ),
    ):
        service = AuthService(mock_db)

        with pytest.raises(InvalidCredentialsException):
            await service.login_user(login_data)

    mock_db.commit.assert_not_awaited()


@pytest.mark.asyncio
async def test_login_user_nonexistent_user(
    mock_db,
    login_data,
):
    user_repository = AsyncMock()
    user_repository.get_by_email.return_value = None

    with (
        patch(
            "app.services.auth.UserRepository",
            return_value=user_repository,
        ),
        patch("app.services.auth.RefreshTokenRepository"),
        patch(
            "app.services.auth.verify_password",
        ) as mock_verify,
    ):
        service = AuthService(mock_db)

        with pytest.raises(InvalidCredentialsException):
            await service.login_user(login_data)

    mock_verify.assert_not_called()
    mock_db.commit.assert_not_awaited()


@pytest.mark.asyncio
async def test_login_user_inactive_account(
    mock_db,
    login_data,
):
    fake_user = SimpleNamespace(
        id=uuid4(),
        hashed_password="hashed_password",
        is_active=False,
    )

    user_repository = AsyncMock()
    user_repository.get_by_email.return_value = fake_user

    with (
        patch(
            "app.services.auth.UserRepository",
            return_value=user_repository,
        ),
        patch("app.services.auth.RefreshTokenRepository"),
        patch(
            "app.services.auth.verify_password",
            return_value=True,
        ),
    ):
        service = AuthService(mock_db)

        with pytest.raises(InactiveUserException):
            await service.login_user(login_data)

    mock_db.commit.assert_not_awaited()


@pytest.mark.asyncio
async def test_login_user_integrity_error(
    mock_db,
    login_data,
):
    fake_user = SimpleNamespace(
        id=uuid4(),
        hashed_password="hashed_password",
        is_active=True,
    )

    user_repository = AsyncMock()
    user_repository.get_by_email.return_value = fake_user

    refresh_repository = AsyncMock()
    refresh_repository.create.side_effect = IntegrityError(
        "INSERT",
        {},
        Exception("Unique constraint violation"),
    )

    with (
        patch(
            "app.services.auth.UserRepository",
            return_value=user_repository,
        ),
        patch(
            "app.services.auth.RefreshTokenRepository",
            return_value=refresh_repository,
        ),
        patch(
            "app.services.auth.verify_password",
            return_value=True,
        ),
        patch(
            "app.services.auth.create_access_token",
            return_value="access-token",
        ),
        patch(
            "app.services.auth.create_refresh_token",
            return_value="refresh-token",
        ),
        patch(
            "app.services.auth.decode_token",
            return_value={
                "jti": "test-jti",
                "exp": int(
                    (
                        datetime.now(UTC) + timedelta(days=7)
                    ).timestamp()
                ),
            },
        ),
    ):
        service = AuthService(mock_db)

        with pytest.raises(ResourceConflictException):
            await service.login_user(login_data)

    mock_db.rollback.assert_awaited_once()
    mock_db.commit.assert_not_awaited()


@pytest.mark.asyncio
async def test_login_user_unexpected_database_error(
    mock_db,
    login_data,
):
    fake_user = SimpleNamespace(
        id=uuid4(),
        hashed_password="hashed_password",
        is_active=True,
    )

    user_repository = AsyncMock()
    user_repository.get_by_email.return_value = fake_user

    refresh_repository = AsyncMock()
    refresh_repository.create.side_effect = RuntimeError(
        "Unexpected database error"
    )

    with (
        patch(
            "app.services.auth.UserRepository",
            return_value=user_repository,
        ),
        patch(
            "app.services.auth.RefreshTokenRepository",
            return_value=refresh_repository,
        ),
        patch(
            "app.services.auth.verify_password",
            return_value=True,
        ),
        patch(
            "app.services.auth.create_access_token",
            return_value="access-token",
        ),
        patch(
            "app.services.auth.create_refresh_token",
            return_value="refresh-token",
        ),
        patch(
            "app.services.auth.decode_token",
            return_value={
                "jti": "test-jti",
                "exp": int(
                    (
                        datetime.now(UTC) + timedelta(days=7)
                    ).timestamp()
                ),
            },
        ),
    ):
        service = AuthService(mock_db)

        with pytest.raises(
            RuntimeError,
            match="Unexpected database error",
        ):
            await service.login_user(login_data)

    mock_db.rollback.assert_awaited_once()
    mock_db.commit.assert_not_awaited()


# ============================================================
# REFRESH TOKEN UNIT TESTS
# ============================================================


@pytest.mark.asyncio
async def test_refresh_tokens_success(mock_db):
    user_id = uuid4()

    fake_user = SimpleNamespace(
        id=user_id,
        is_active=True,
    )

    old_token = SimpleNamespace(
        user_id=user_id,
        revoked_at=None,
    )

    user_repository = AsyncMock()
    user_repository.get_by_id.return_value = fake_user

    refresh_repository = AsyncMock()
    refresh_repository.get_active_token_for_update.return_value = (
        old_token
    )

    new_payload = {
        "jti": "new-refresh-jti",
        "exp": int(
            (datetime.now(UTC) + timedelta(days=7)).timestamp()
        ),
    }

    raw_old_token = "old-refresh-token"
    raw_new_token = "new-refresh-token"

    expected_old_hash = hashlib.sha256(
        raw_old_token.encode("utf-8")
    ).hexdigest()

    with (
        patch(
            "app.services.auth.UserRepository",
            return_value=user_repository,
        ),
        patch(
            "app.services.auth.RefreshTokenRepository",
            return_value=refresh_repository,
        ),
        patch(
            "app.services.auth.verify_token_type",
            return_value={
                "sub": str(user_id),
                "jti": "old-refresh-jti",
            },
        ),
        patch(
            "app.services.auth.create_access_token",
            return_value="new-access-token",
        ),
        patch(
            "app.services.auth.create_refresh_token",
            return_value=raw_new_token,
        ),
        patch(
            "app.services.auth.decode_token",
            return_value=new_payload,
        ),
    ):
        old_token.token_hash = expected_old_hash

        service = AuthService(mock_db)

        result = await service.refresh_tokens(raw_old_token)

    assert result.access_token == "new-access-token"
    assert result.refresh_token == raw_new_token
    assert result.token_type == "bearer"
    assert result.expires_in > 0

    user_repository.get_by_id.assert_awaited_once_with(user_id)

    refresh_repository.get_active_token_for_update.assert_awaited_once_with(
        "old-refresh-jti"
    )

    refresh_repository.revoke_token.assert_awaited_once_with(
        old_token
    )

    refresh_repository.create.assert_awaited_once()

    saved_data = refresh_repository.create.await_args.args[0]

    assert saved_data["user_id"] == user_id
    assert saved_data["jti"] == "new-refresh-jti"
    assert saved_data["token_hash"] == hashlib.sha256(
        raw_new_token.encode("utf-8")
    ).hexdigest()

    mock_db.commit.assert_awaited_once()
    mock_db.rollback.assert_not_awaited()


@pytest.mark.asyncio
async def test_refresh_tokens_invalid_token(mock_db):
    refresh_repository = AsyncMock()

    with (
        patch(
            "app.services.auth.UserRepository",
        ),
        patch(
            "app.services.auth.RefreshTokenRepository",
            return_value=refresh_repository,
        ),
        patch(
            "app.services.auth.verify_token_type",
            return_value=None,
        ),
    ):
        service = AuthService(mock_db)

        with pytest.raises(AuthenticationException):
            await service.refresh_tokens("invalid-token")

    refresh_repository.get_active_token_for_update.assert_not_awaited()
    mock_db.commit.assert_not_awaited()


@pytest.mark.asyncio
async def test_refresh_tokens_inactive_user(mock_db):
    user_id = uuid4()

    fake_user = SimpleNamespace(
        id=user_id,
        is_active=False,
    )

    old_token = SimpleNamespace(
        user_id=user_id,
        revoked_at=None,
        token_hash=hashlib.sha256(
            b"valid-refresh-token"
        ).hexdigest(),
    )

    user_repository = AsyncMock()
    user_repository.get_by_id.return_value = fake_user

    refresh_repository = AsyncMock()
    refresh_repository.get_active_token_for_update.return_value = (
        old_token
    )

    with (
        patch(
            "app.services.auth.UserRepository",
            return_value=user_repository,
        ),
        patch(
            "app.services.auth.RefreshTokenRepository",
            return_value=refresh_repository,
        ),
        patch(
            "app.services.auth.verify_token_type",
            return_value={
                "sub": str(user_id),
                "jti": "test-jti",
            },
        ),
    ):
        service = AuthService(mock_db)

        with pytest.raises(InactiveUserException):
            await service.refresh_tokens("valid-refresh-token")

    refresh_repository.revoke_token.assert_not_awaited()
    refresh_repository.create.assert_not_awaited()
    mock_db.commit.assert_not_awaited()


@pytest.mark.asyncio
async def test_refresh_tokens_hash_mismatch(mock_db):
    user_id = uuid4()

    old_token = SimpleNamespace(
        user_id=user_id,
        revoked_at=None,
        token_hash="incorrect-stored-hash",
    )

    refresh_repository = AsyncMock()
    refresh_repository.get_active_token_for_update.return_value = (
        old_token
    )

    with (
        patch(
            "app.services.auth.UserRepository",
        ),
        patch(
            "app.services.auth.RefreshTokenRepository",
            return_value=refresh_repository,
        ),
        patch(
            "app.services.auth.verify_token_type",
            return_value={
                "sub": str(user_id),
                "jti": "test-jti",
            },
        ),
    ):
        service = AuthService(mock_db)

        with pytest.raises(AuthenticationException):
            await service.refresh_tokens("valid-refresh-token")

    refresh_repository.revoke_token.assert_not_awaited()
    refresh_repository.create.assert_not_awaited()
    mock_db.commit.assert_not_awaited()


@pytest.mark.asyncio
async def test_refresh_tokens_database_error_rolls_back(
    mock_db,
):
    user_id = uuid4()

    fake_user = SimpleNamespace(
        id=user_id,
        is_active=True,
    )

    old_token = SimpleNamespace(
        user_id=user_id,
        revoked_at=None,
        token_hash=hashlib.sha256(
            b"old-refresh-token"
        ).hexdigest(),
    )

    user_repository = AsyncMock()
    user_repository.get_by_id.return_value = fake_user

    refresh_repository = AsyncMock()
    refresh_repository.get_active_token_for_update.return_value = (
        old_token
    )
    refresh_repository.create.side_effect = RuntimeError(
        "Database insert failed"
    )

    with (
        patch(
            "app.services.auth.UserRepository",
            return_value=user_repository,
        ),
        patch(
            "app.services.auth.RefreshTokenRepository",
            return_value=refresh_repository,
        ),
        patch(
            "app.services.auth.verify_token_type",
            return_value={
                "sub": str(user_id),
                "jti": "old-jti",
            },
        ),
        patch(
            "app.services.auth.create_access_token",
            return_value="new-access-token",
        ),
        patch(
            "app.services.auth.create_refresh_token",
            return_value="new-refresh-token",
        ),
        patch(
            "app.services.auth.decode_token",
            return_value={
                "jti": "new-jti",
                "exp": int(
                    (
                        datetime.now(UTC) + timedelta(days=7)
                    ).timestamp()
                ),
            },
        ),
    ):
        service = AuthService(mock_db)

        with pytest.raises(
            RuntimeError,
            match="Database insert failed",
        ):
            await service.refresh_tokens("old-refresh-token")

    refresh_repository.revoke_token.assert_awaited_once_with(
        old_token
    )
    refresh_repository.create.assert_awaited_once()

    mock_db.rollback.assert_awaited_once()
    mock_db.commit.assert_not_awaited()


# ============================================================
# LOGOUT UNIT TESTS
# ============================================================


@pytest.mark.asyncio
async def test_logout_success(mock_db):
    user_id = uuid4()

    fake_user = SimpleNamespace(
        id=user_id,
        is_active=True,
    )

    stored_token = SimpleNamespace(
        user_id=user_id,
        revoked_at=None,
        token_hash=hashlib.sha256(
            b"valid-refresh-token"
        ).hexdigest(),
    )

    user_repository = AsyncMock()
    user_repository.get_by_id.return_value = fake_user

    refresh_repository = AsyncMock()
    refresh_repository.get_active_token_for_update.return_value = (
        stored_token
    )

    with (
        patch(
            "app.services.auth.UserRepository",
            return_value=user_repository,
        ),
        patch(
            "app.services.auth.RefreshTokenRepository",
            return_value=refresh_repository,
        ),
        patch(
            "app.services.auth.verify_token_type",
            return_value={
                "sub": str(user_id),
                "jti": "logout-jti",
            },
        ),
    ):
        service = AuthService(mock_db)

        result = await service.logout("valid-refresh-token")

    assert result == {
        "success": "true",
        "message": "Successfully logged out",
    }

    refresh_repository.revoke_token.assert_awaited_once_with(
        stored_token
    )

    mock_db.commit.assert_awaited_once()
    mock_db.rollback.assert_not_awaited()


@pytest.mark.asyncio
async def test_logout_invalid_token(mock_db):
    refresh_repository = AsyncMock()

    with (
        patch(
            "app.services.auth.UserRepository",
        ),
        patch(
            "app.services.auth.RefreshTokenRepository",
            return_value=refresh_repository,
        ),
        patch(
            "app.services.auth.verify_token_type",
            return_value=None,
        ),
    ):
        service = AuthService(mock_db)

        with pytest.raises(AuthenticationException):
            await service.logout("invalid-token")

    refresh_repository.revoke_token.assert_not_awaited()
    mock_db.commit.assert_not_awaited()
