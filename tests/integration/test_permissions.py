import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.user import User


async def register_and_login(
    client: AsyncClient,
) -> str:
    await client.post(
        "/api/v1/auth/register",
        json={
            "full_name": "Permission Test User",
            "email": "permission@example.com",
            "password": "StrongPassword123!",
        },
    )

    response = await client.post(
        "/api/v1/auth/login",
        json={
            "email": "permission@example.com",
            "password": "StrongPassword123!",
        },
    )

    assert response.status_code == 200

    return response.json()["access_token"]


async def create_super_admin(
    client: AsyncClient,
    db_session: AsyncSession,
) -> str:
    access_token = await register_and_login(client)

    result = await db_session.execute(
        select(User).where(
            User.email == "permission@example.com"
        )
    )

    user = result.scalar_one()
    user.is_super_admin = True

    await db_session.flush()

    return access_token


@pytest.mark.asyncio
async def test_create_permission_success(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    access_token = await create_super_admin(
        client,
        db_session,
    )

    response = await client.post(
        "/api/v1/permissions/",
        headers={
            "Authorization": f"Bearer {access_token}",
        },
        json={
            "name": "users.create",
            "resource": "users",
            "action": "create",
            "description": "Create users",
        },
    )

    assert response.status_code == 201

    data = response.json()

    assert data["name"] == "users.create"
    assert data["resource"] == "users"
    assert data["action"] == "create"
    assert data["description"] == "Create users"
    assert data["is_system_permission"] is True


@pytest.mark.asyncio
async def test_create_duplicate_permission_name(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    access_token = await create_super_admin(
        client,
        db_session,
    )

    endpoint = "/api/v1/permissions/"
    headers = {
        "Authorization": f"Bearer {access_token}",
    }

    permission_data = {
        "name": "users.create",
        "resource": "users",
        "action": "create",
    }

    first_response = await client.post(
        endpoint,
        headers=headers,
        json=permission_data,
    )

    second_response = await client.post(
        endpoint,
        headers=headers,
        json=permission_data,
    )

    assert first_response.status_code == 201
    assert second_response.status_code == 409


@pytest.mark.asyncio
async def test_create_duplicate_resource_action(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    access_token = await create_super_admin(
        client,
        db_session,
    )

    endpoint = "/api/v1/permissions/"
    headers = {
        "Authorization": f"Bearer {access_token}",
    }

    first_response = await client.post(
        endpoint,
        headers=headers,
        json={
            "name": "users.create",
            "resource": "users",
            "action": "create",
        },
    )

    second_response = await client.post(
        endpoint,
        headers=headers,
        json={
            "name": "users.add",
            "resource": "users",
            "action": "create",
        },
    )

    assert first_response.status_code == 201
    assert second_response.status_code == 409


@pytest.mark.asyncio
async def test_regular_user_cannot_create_permission(
    client: AsyncClient,
) -> None:
    access_token = await register_and_login(client)

    response = await client.post(
        "/api/v1/permissions/",
        headers={
            "Authorization": f"Bearer {access_token}",
        },
        json={
            "name": "users.create",
            "resource": "users",
            "action": "create",
        },
    )

    assert response.status_code == 403


@pytest.mark.asyncio
async def test_create_permission_without_token(
    client: AsyncClient,
) -> None:
    response = await client.post(
        "/api/v1/permissions/",
        json={
            "name": "users.create",
            "resource": "users",
            "action": "create",
        },
    )

    assert response.status_code == 401


@pytest.mark.asyncio
async def test_get_all_permissions_success(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    access_token = await create_super_admin(
        client,
        db_session,
    )

    create_response = await client.post(
        "/api/v1/permissions/",
        headers={
            "Authorization": f"Bearer {access_token}",
        },
        json={
            "name": "users.read",
            "resource": "users",
            "action": "read",
        },
    )

    assert create_response.status_code == 201

    response = await client.get(
        "/api/v1/permissions/",
        headers={
            "Authorization": f"Bearer {access_token}",
        },
    )

    assert response.status_code == 200

    data = response.json()

    assert isinstance(data, list)
    assert len(data) >= 1


@pytest.mark.asyncio
async def test_regular_user_cannot_get_permissions(
    client: AsyncClient,
) -> None:
    access_token = await register_and_login(client)

    response = await client.get(
        "/api/v1/permissions/",
        headers={
            "Authorization": f"Bearer {access_token}",
        },
    )

    assert response.status_code == 403


@pytest.mark.asyncio
async def test_get_permissions_without_token(
    client: AsyncClient,
) -> None:
    response = await client.get(
        "/api/v1/permissions/",
    )

    assert response.status_code == 401


@pytest.mark.asyncio
async def test_get_permissions_rejects_invalid_pagination(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    access_token = await create_super_admin(
        client,
        db_session,
    )

    response = await client.get(
        "/api/v1/permissions/?offset=0&limit=101",
        headers={
            "Authorization": f"Bearer {access_token}",
        },
    )

    assert response.status_code == 422
