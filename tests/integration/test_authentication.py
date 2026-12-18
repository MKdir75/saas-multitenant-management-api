import hashlib
from uuid import uuid4

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import decode_token, verify_password
from app.models.refresh_token import RefreshToken
from app.models.user import User


@pytest.mark.asyncio
async def test_register_user_success(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    password = "StrongPassword123!"
    email = f"test_{uuid4().hex[:10]}@example.com"

    response = await client.post(
        "/api/v1/auth/register",
        json={
            "full_name": "Test User",
            "email": email,
            "password": password,
        },
    )

    assert response.status_code == 201

    data = response.json()

    assert data["id"] is not None
    assert data["full_name"] == "Test User"
    assert data["email"] == email
    assert data["is_active"] is True
    assert data["is_verified"] is False

    assert "password" not in data
    assert "hashed_password" not in data

    result = await db_session.execute(
        select(User).where(User.email == email)
    )
    user = result.scalar_one_or_none()

    assert user is not None
    assert user.hashed_password != password
    assert verify_password(password, user.hashed_password)


@pytest.mark.asyncio
async def test_register_user_duplicate_email(
    client: AsyncClient,
) -> None:
    email = f"duplicate_{uuid4().hex[:10]}@example.com"

    payload = {
        "full_name": "Test User",
        "email": email,
        "password": "StrongPassword123!",
    }

    first_response = await client.post(
        "/api/v1/auth/register",
        json=payload,
    )

    second_response = await client.post(
        "/api/v1/auth/register",
        json=payload,
    )

    assert first_response.status_code == 201
    assert second_response.status_code == 409
    assert second_response.json()["message"] == (
        "Email is already registered"
    )


@pytest.mark.asyncio
async def test_register_user_invalid_email(
    client: AsyncClient,
) -> None:
    response = await client.post(
        "/api/v1/auth/register",
        json={
            "full_name": "Test User",
            "email": "invalid-email",
            "password": "StrongPassword123!",
        },
    )

    assert response.status_code == 422


@pytest.mark.asyncio
async def test_register_user_short_password(
    client: AsyncClient,
) -> None:
    response = await client.post(
        "/api/v1/auth/register",
        json={
            "full_name": "Test User",
            "email": f"short_{uuid4().hex[:10]}@example.com",
            "password": "123",
        },
    )

    assert response.status_code == 422


@pytest.mark.asyncio
async def test_login_user_success(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    email = f"login_{uuid4().hex[:10]}@example.com"
    password = "StrongPassword123!"

    register_response = await client.post(
        "/api/v1/auth/register",
        json={
            "full_name": "Login User",
            "email": email,
            "password": password,
        },
    )

    assert register_response.status_code == 201

    response = await client.post(
        "/api/v1/auth/login",
        json={
            "email": email,
            "password": password,
        },
    )

    assert response.status_code == 200

    data = response.json()

    assert data["access_token"]
    assert data["refresh_token"]
    assert data["token_type"] == "bearer"
    assert data["expires_in"] > 0

    payload = decode_token(data["refresh_token"])

    assert payload is not None
    assert payload["type"] == "refresh"

    result = await db_session.execute(
        select(RefreshToken).where(
            RefreshToken.jti == payload["jti"]
        )
    )
    stored_token = result.scalar_one_or_none()

    assert stored_token is not None
    assert stored_token.token_hash == hashlib.sha256(
        data["refresh_token"].encode("utf-8")
    ).hexdigest()

    assert stored_token.token_hash != data["refresh_token"]
    assert stored_token.user_id is not None
    assert stored_token.revoked_at is None


@pytest.mark.asyncio
async def test_login_user_invalid_password(
    client: AsyncClient,
) -> None:
    email = f"wrong_password_{uuid4().hex[:10]}@example.com"

    register_response = await client.post(
        "/api/v1/auth/register",
        json={
            "full_name": "Login User",
            "email": email,
            "password": "StrongPassword123!",
        },
    )

    assert register_response.status_code == 201

    response = await client.post(
        "/api/v1/auth/login",
        json={
            "email": email,
            "password": "WrongPassword123!",
        },
    )

    assert response.status_code == 401
    assert response.json()["message"] == (
        "Invalid email or password"
    )


@pytest.mark.asyncio
async def test_login_user_inactive_account(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    email = f"inactive_{uuid4().hex[:10]}@example.com"
    password = "StrongPassword123!"

    register_response = await client.post(
        "/api/v1/auth/register",
        json={
            "full_name": "Inactive User",
            "email": email,
            "password": password,
        },
    )

    assert register_response.status_code == 201

    result = await db_session.execute(
        select(User).where(User.email == email)
    )
    user = result.scalar_one()

    user.is_active = False
    await db_session.flush()

    response = await client.post(
        "/api/v1/auth/login",
        json={
            "email": email,
            "password": password,
        },
    )

    assert response.status_code == 403
    assert response.json()["message"] == (
        "User account is inactive"
    )


@pytest.mark.asyncio
async def test_refresh_token_success(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    email = f"refresh_{uuid4().hex[:10]}@example.com"
    password = "StrongPassword123!"

    register_response = await client.post(
        "/api/v1/auth/register",
        json={
            "full_name": "Refresh User",
            "email": email,
            "password": password,
        },
    )
    assert register_response.status_code == 201

    login_response = await client.post(
        "/api/v1/auth/login",
        json={
            "email": email,
            "password": password,
        },
    )
    assert login_response.status_code == 200

    old_refresh_token = login_response.json()["refresh_token"]
    old_payload = decode_token(old_refresh_token)

    assert old_payload is not None

    response = await client.post(
        "/api/v1/auth/refresh",
        json={"refresh_token": old_refresh_token},
    )

    assert response.status_code == 200

    data = response.json()

    assert data["access_token"]
    assert data["refresh_token"]
    assert data["refresh_token"] != old_refresh_token
    assert data["token_type"] == "bearer"
    assert data["expires_in"] > 0

    new_payload = decode_token(data["refresh_token"])

    assert new_payload is not None
    assert new_payload["type"] == "refresh"

    old_result = await db_session.execute(
        select(RefreshToken).where(
            RefreshToken.jti == old_payload["jti"]
        )
    )
    old_record = old_result.scalar_one()

    assert old_record.revoked_at is not None

    new_result = await db_session.execute(
        select(RefreshToken).where(
            RefreshToken.jti == new_payload["jti"]
        )
    )
    new_record = new_result.scalar_one_or_none()

    assert new_record is not None
    assert new_record.revoked_at is None
    assert new_record.token_hash == hashlib.sha256(
        data["refresh_token"].encode("utf-8")
    ).hexdigest()


@pytest.mark.asyncio
async def test_refresh_token_reuse_rejected(
    client: AsyncClient,
) -> None:
    email = f"reuse_{uuid4().hex[:10]}@example.com"
    password = "StrongPassword123!"

    await client.post(
        "/api/v1/auth/register",
        json={
            "full_name": "Reuse User",
            "email": email,
            "password": password,
        },
    )

    login_response = await client.post(
        "/api/v1/auth/login",
        json={
            "email": email,
            "password": password,
        },
    )

    old_refresh_token = login_response.json()["refresh_token"]

    first_response = await client.post(
        "/api/v1/auth/refresh",
        json={"refresh_token": old_refresh_token},
    )

    second_response = await client.post(
        "/api/v1/auth/refresh",
        json={"refresh_token": old_refresh_token},
    )

    assert first_response.status_code == 200
    assert second_response.status_code == 401
    assert second_response.json()["message"] == (
        "Invalid or expired refresh token"
    )


@pytest.mark.asyncio
async def test_refresh_token_invalid_token(
    client: AsyncClient,
) -> None:
    response = await client.post(
        "/api/v1/auth/refresh",
        json={"refresh_token": "invalid-token"},
    )

    assert response.status_code == 401
    assert response.json()["message"] == (
        "Invalid or expired refresh token"
    )


@pytest.mark.asyncio
async def test_logout_success(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    email = f"logout_{uuid4().hex[:10]}@example.com"
    password = "StrongPassword123!"

    await client.post(
        "/api/v1/auth/register",
        json={
            "full_name": "Logout User",
            "email": email,
            "password": password,
        },
    )

    login_response = await client.post(
        "/api/v1/auth/login",
        json={
            "email": email,
            "password": password,
        },
    )

    refresh_token = login_response.json()["refresh_token"]
    payload = decode_token(refresh_token)

    assert payload is not None

    response = await client.post(
        "/api/v1/auth/logout",
        json={"refresh_token": refresh_token},
    )

    assert response.status_code == 200
    assert response.json()["success"] == "true"
    assert response.json()["message"] == (
        "Successfully logged out"
    )

    result = await db_session.execute(
        select(RefreshToken).where(
            RefreshToken.jti == payload["jti"]
        )
    )
    stored_token = result.scalar_one()

    assert stored_token.revoked_at is not None


@pytest.mark.asyncio
async def test_logout_invalid_token(
    client: AsyncClient,
) -> None:
    response = await client.post(
        "/api/v1/auth/logout",
        json={"refresh_token": "invalid-token"},
    )

    assert response.status_code == 401
    assert response.json()["message"] == (
        "Invalid or expired refresh token"
    )
