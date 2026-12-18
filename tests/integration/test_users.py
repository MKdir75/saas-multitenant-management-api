from uuid import uuid4

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.user import User


@pytest.fixture
def user_payload() -> dict[str, str]:
    return {
        "full_name": "Test User",
        "email": f"user_{uuid4().hex[:10]}@example.com",
        "password": "StrongPassword123!",
    }


async def register_and_login(
    client: AsyncClient,
    user_payload: dict[str, str],
) -> tuple[dict, str]:
    register_response = await client.post(
        "/api/v1/auth/register",
        json=user_payload,
    )

    assert register_response.status_code == 201

    login_response = await client.post(
        "/api/v1/auth/login",
        json={
            "email": user_payload["email"],
            "password": user_payload["password"],
        },
    )

    assert login_response.status_code == 200

    data = login_response.json()

    return data, data["access_token"]


@pytest.mark.asyncio
async def test_get_my_profile_success(
    client: AsyncClient,
    user_payload: dict[str, str],
) -> None:
    _, access_token = await register_and_login(
        client,
        user_payload,
    )

    response = await client.get(
        "/api/v1/users/me",
        headers={
            "Authorization": f"Bearer {access_token}",
        },
    )

    assert response.status_code == 200

    data = response.json()

    assert data["full_name"] == user_payload["full_name"]
    assert data["email"] == user_payload["email"]
    assert data["is_active"] is True
    assert data["is_verified"] is False

    assert "password" not in data
    assert "hashed_password" not in data


@pytest.mark.asyncio
async def test_get_my_profile_without_token(
    client: AsyncClient,
) -> None:
    response = await client.get(
        "/api/v1/users/me",
    )

    assert response.status_code == 401


@pytest.mark.asyncio
async def test_update_my_profile_success(
    client: AsyncClient,
    db_session: AsyncSession,
    user_payload: dict[str, str],
) -> None:
    _, access_token = await register_and_login(
        client,
        user_payload,
    )

    new_name = "Updated Test User"

    response = await client.patch(
        "/api/v1/users/me",
        headers={
            "Authorization": f"Bearer {access_token}",
        },
        json={
            "full_name": new_name,
        },
    )

    assert response.status_code == 200
    assert response.json()["full_name"] == new_name

    result = await db_session.execute(
        select(User).where(
            User.email == user_payload["email"],
        )
    )

    user = result.scalar_one()

    assert user.full_name == new_name


@pytest.mark.asyncio
async def test_update_my_profile_without_token(
    client: AsyncClient,
) -> None:
    response = await client.patch(
        "/api/v1/users/me",
        json={
            "full_name": "Updated User",
        },
    )

    assert response.status_code == 401


@pytest.mark.asyncio
async def test_update_my_profile_empty_body(
    client: AsyncClient,
    user_payload: dict[str, str],
) -> None:
    _, access_token = await register_and_login(
        client,
        user_payload,
    )

    response = await client.patch(
        "/api/v1/users/me",
        headers={
            "Authorization": f"Bearer {access_token}",
        },
        json={},
    )

    assert response.status_code == 422


@pytest.mark.asyncio
async def test_update_my_profile_null_name(
    client: AsyncClient,
    user_payload: dict[str, str],
) -> None:
    _, access_token = await register_and_login(
        client,
        user_payload,
    )

    response = await client.patch(
        "/api/v1/users/me",
        headers={
            "Authorization": f"Bearer {access_token}",
        },
        json={
            "full_name": None,
        },
    )

    assert response.status_code == 422


@pytest.mark.asyncio
async def test_update_my_profile_rejects_email(
    client: AsyncClient,
    user_payload: dict[str, str],
) -> None:
    _, access_token = await register_and_login(
        client,
        user_payload,
    )

    response = await client.patch(
        "/api/v1/users/me",
        headers={
            "Authorization": f"Bearer {access_token}",
        },
        json={
            "email": "new@example.com",
        },
    )

    assert response.status_code == 422


@pytest.mark.asyncio
async def test_get_my_profile_invalid_token(
    client: AsyncClient,
) -> None:
    response = await client.get(
        "/api/v1/users/me",
        headers={
            "Authorization": "Bearer invalid-token",
        },
    )

    assert response.status_code == 401
