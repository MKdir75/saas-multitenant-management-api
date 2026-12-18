from uuid import UUID, uuid4

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.organization import Organization
from app.models.permission import Permission
from app.models.role import Role


async def register_and_login(
    client: AsyncClient,
    email_prefix: str = "role_permission",
) -> tuple[UUID, str]:
    email = f"{email_prefix}_{uuid4().hex[:10]}@example.com"
    password = "StrongPassword123!"

    register_response = await client.post(
        "/api/v1/auth/register",
        json={
            "full_name": "Role Permission Test User",
            "email": email,
            "password": password,
        },
    )

    assert register_response.status_code == 201

    user_id = UUID(register_response.json()["id"])

    login_response = await client.post(
        "/api/v1/auth/login",
        json={
            "email": email,
            "password": password,
        },
    )

    assert login_response.status_code == 200

    return user_id, login_response.json()["access_token"]


async def create_organization(
    client: AsyncClient,
    access_token: str,
) -> UUID:
    response = await client.post(
        "/api/v1/organizations/",
        headers={
            "Authorization": f"Bearer {access_token}",
        },
        json={
            "name": "Role Permission Organization",
            "slug": f"role-permission-{uuid4().hex[:10]}",
        },
    )

    assert response.status_code == 201

    return UUID(response.json()["id"])


async def create_permission(
    db_session: AsyncSession,
    name: str = "users.read",
) -> Permission:
    permission = Permission(
        name=name,
        resource=name.split(".")[0],
        action=name.split(".")[1],
        description="Integration test permission",
        is_system_permission=True,
    )

    db_session.add(permission)
    await db_session.flush()

    return permission


async def create_regular_member(
    client: AsyncClient,
    db_session: AsyncSession,
    organization_id: UUID,
) -> tuple[UUID, str]:
    user_id, access_token = await register_and_login(
        client,
        email_prefix="regular_member",
    )

    member_role = Role(
        organization_id=organization_id,
        name=f"MEMBER_{uuid4().hex[:8]}",
        description="Regular member",
        is_system_role=False,
        is_active=True,
    )

    db_session.add(member_role)
    await db_session.flush()

    from app.models.membership import Membership

    membership = Membership(
        user_id=user_id,
        organization_id=organization_id,
        role_id=member_role.id,
        is_active=True,
    )

    db_session.add(membership)
    await db_session.flush()

    return user_id, access_token


async def create_test_role(
    db_session: AsyncSession,
    organization_id: UUID,
) -> Role:
    role = Role(
        organization_id=organization_id,
        name=f"MANAGER_{uuid4().hex[:8]}",
        description="Test manager role",
        is_system_role=False,
        is_active=True,
    )

    db_session.add(role)
    await db_session.flush()

    return role


@pytest.mark.asyncio
async def test_assign_permission_success(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    _, access_token = await register_and_login(client)

    organization_id = await create_organization(
        client,
        access_token,
    )

    role = await create_test_role(
        db_session,
        organization_id,
    )

    permission = await create_permission(db_session)

    response = await client.post(
        (
            f"/api/v1/organizations/{organization_id}"
            f"/roles/{role.id}/permissions"
        ),
        headers={
            "Authorization": f"Bearer {access_token}",
        },
        json={
            "permission_id": str(permission.id),
        },
    )

    assert response.status_code == 201

    data = response.json()

    assert data["role_id"] == str(role.id)
    assert data["permission_id"] == str(permission.id)


@pytest.mark.asyncio
async def test_assign_duplicate_permission(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    _, access_token = await register_and_login(client)

    organization_id = await create_organization(
        client,
        access_token,
    )

    role = await create_test_role(
        db_session,
        organization_id,
    )

    permission = await create_permission(db_session)

    endpoint = (
        f"/api/v1/organizations/{organization_id}"
        f"/roles/{role.id}/permissions"
    )

    headers = {
        "Authorization": f"Bearer {access_token}",
    }

    payload = {
        "permission_id": str(permission.id),
    }

    first_response = await client.post(
        endpoint,
        headers=headers,
        json=payload,
    )

    second_response = await client.post(
        endpoint,
        headers=headers,
        json=payload,
    )

    assert first_response.status_code == 201
    assert second_response.status_code == 409


@pytest.mark.asyncio
async def test_get_role_permissions_success(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    _, access_token = await register_and_login(client)

    organization_id = await create_organization(
        client,
        access_token,
    )

    role = await create_test_role(
        db_session,
        organization_id,
    )

    permission = await create_permission(db_session)

    assign_response = await client.post(
        (
            f"/api/v1/organizations/{organization_id}"
            f"/roles/{role.id}/permissions"
        ),
        headers={
            "Authorization": f"Bearer {access_token}",
        },
        json={
            "permission_id": str(permission.id),
        },
    )

    assert assign_response.status_code == 201

    response = await client.get(
        (
            f"/api/v1/organizations/{organization_id}"
            f"/roles/{role.id}/permissions"
        ),
        headers={
            "Authorization": f"Bearer {access_token}",
        },
    )

    assert response.status_code == 200

    data = response.json()

    assert data["role_id"] == str(role.id)
    assert len(data["permissions"]) == 1
    assert data["permissions"][0]["id"] == str(permission.id)
    assert data["permissions"][0]["name"] == "users.read"


@pytest.mark.asyncio
async def test_remove_role_permission_success(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    _, access_token = await register_and_login(client)

    organization_id = await create_organization(
        client,
        access_token,
    )

    role = await create_test_role(
        db_session,
        organization_id,
    )

    permission = await create_permission(db_session)

    assign_response = await client.post(
        (
            f"/api/v1/organizations/{organization_id}"
            f"/roles/{role.id}/permissions"
        ),
        headers={
            "Authorization": f"Bearer {access_token}",
        },
        json={
            "permission_id": str(permission.id),
        },
    )

    assert assign_response.status_code == 201

    response = await client.delete(
        (
            f"/api/v1/organizations/{organization_id}"
            f"/roles/{role.id}/permissions/{permission.id}"
        ),
        headers={
            "Authorization": f"Bearer {access_token}",
        },
    )

    assert response.status_code == 204

    result = await db_session.execute(
        select(Permission).where(
            Permission.id == permission.id,
        )
    )

    assert result.scalar_one_or_none() is not None


@pytest.mark.asyncio
async def test_remove_unassigned_permission(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    _, access_token = await register_and_login(client)

    organization_id = await create_organization(
        client,
        access_token,
    )

    role = await create_test_role(
        db_session,
        organization_id,
    )

    permission = await create_permission(db_session)

    response = await client.delete(
        (
            f"/api/v1/organizations/{organization_id}"
            f"/roles/{role.id}/permissions/{permission.id}"
        ),
        headers={
            "Authorization": f"Bearer {access_token}",
        },
    )

    assert response.status_code == 404


@pytest.mark.asyncio
async def test_regular_member_cannot_assign_permission(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    _, admin_token = await register_and_login(client)

    organization_id = await create_organization(
        client,
        admin_token,
    )

    _, member_token = await create_regular_member(
        client,
        db_session,
        organization_id,
    )

    role = await create_test_role(
        db_session,
        organization_id,
    )

    permission = await create_permission(db_session)

    response = await client.post(
        (
            f"/api/v1/organizations/{organization_id}"
            f"/roles/{role.id}/permissions"
        ),
        headers={
            "Authorization": f"Bearer {member_token}",
        },
        json={
            "permission_id": str(permission.id),
        },
    )

    assert response.status_code == 403


@pytest.mark.asyncio
async def test_assign_permission_without_token(
    client: AsyncClient,
) -> None:
    organization_id = uuid4()
    role_id = uuid4()

    response = await client.post(
        (
            f"/api/v1/organizations/{organization_id}"
            f"/roles/{role_id}/permissions"
        ),
        json={
            "permission_id": str(uuid4()),
        },
    )

    assert response.status_code == 401


@pytest.mark.asyncio
async def test_assign_nonexistent_permission(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    _, access_token = await register_and_login(client)

    organization_id = await create_organization(
        client,
        access_token,
    )

    role = await create_test_role(
        db_session,
        organization_id,
    )

    response = await client.post(
        (
            f"/api/v1/organizations/{organization_id}"
            f"/roles/{role.id}/permissions"
        ),
        headers={
            "Authorization": f"Bearer {access_token}",
        },
        json={
            "permission_id": str(uuid4()),
        },
    )

    assert response.status_code == 404


@pytest.mark.asyncio
async def test_assign_permission_to_other_organization_role(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    _, access_token = await register_and_login(client)

    organization_id = await create_organization(
        client,
        access_token,
    )

    other_organization = Organization(
        name="Foreign Organization",
        slug=f"foreign-{uuid4().hex[:10]}",
        is_active=True,
    )

    db_session.add(other_organization)
    await db_session.flush()

    other_role = Role(
        organization_id=other_organization.id,
        name="FOREIGN_ROLE",
        is_system_role=False,
        is_active=True,
    )

    db_session.add(other_role)
    await db_session.flush()

    permission = await create_permission(db_session)

    response = await client.post(
        (
            f"/api/v1/organizations/{organization_id}"
            f"/roles/{other_role.id}/permissions"
        ),
        headers={
            "Authorization": f"Bearer {access_token}",
        },
        json={
            "permission_id": str(permission.id),
        },
    )

    assert response.status_code == 403


@pytest.mark.asyncio
async def test_get_role_permissions_without_token(
    client: AsyncClient,
) -> None:
    response = await client.get(
        (
            f"/api/v1/organizations/{uuid4()}"
            f"/roles/{uuid4()}/permissions"
        ),
    )

    assert response.status_code == 401


@pytest.mark.asyncio
async def test_remove_permission_without_token(
    client: AsyncClient,
) -> None:
    response = await client.delete(
        (
            f"/api/v1/organizations/{uuid4()}"
            f"/roles/{uuid4()}/permissions/{uuid4()}"
        ),
    )

    assert response.status_code == 401
