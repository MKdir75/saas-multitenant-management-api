from uuid import UUID, uuid4

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.membership import Membership
from app.models.organization import Organization
from app.models.role import Role


async def register_and_login(
    client: AsyncClient,
    email_prefix: str = "role_user",
) -> tuple[UUID, str]:
    email = f"{email_prefix}_{uuid4().hex[:10]}@example.com"
    password = "StrongPassword123!"

    register_response = await client.post(
        "/api/v1/auth/register",
        json={
            "full_name": "Role Test User",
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
            "name": "Role Test Organization",
            "slug": f"role-org-{uuid4().hex[:10]}",
            "description": "Role integration test",
        },
    )

    assert response.status_code == 201

    return UUID(response.json()["id"])


async def create_regular_member(
    client: AsyncClient,
    db_session: AsyncSession,
    organization_id: UUID,
) -> UUID:
    user_id, _ = await register_and_login(
        client,
        email_prefix="regular_member",
    )

    member_role = Role(
        organization_id=organization_id,
        name=f"MEMBER_{uuid4().hex[:8]}",
        description="Regular organization member",
        is_system_role=False,
        is_active=True,
    )

    db_session.add(member_role)
    await db_session.flush()

    membership = Membership(
        user_id=user_id,
        organization_id=organization_id,
        role_id=member_role.id,
        is_active=True,
    )

    db_session.add(membership)
    await db_session.flush()

    return user_id


@pytest.mark.asyncio
async def test_create_role_success(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    _, access_token = await register_and_login(client)

    organization_id = await create_organization(
        client,
        access_token,
    )

    response = await client.post(
        f"/api/v1/organizations/{organization_id}/roles",
        headers={
            "Authorization": f"Bearer {access_token}",
        },
        json={
            "name": "manager",
            "description": "Organization manager",
        },
    )

    assert response.status_code == 201

    data = response.json()

    assert data["organization_id"] == str(organization_id)
    assert data["name"] == "MANAGER"
    assert data["description"] == "Organization manager"
    assert data["is_system_role"] is False
    assert data["is_active"] is True

    result = await db_session.execute(
        select(Role).where(
            Role.id == UUID(data["id"]),
        )
    )

    role = result.scalar_one()

    assert role.name == "MANAGER"


@pytest.mark.asyncio
async def test_create_role_without_token(
    client: AsyncClient,
) -> None:
    organization_id = uuid4()

    response = await client.post(
        f"/api/v1/organizations/{organization_id}/roles",
        json={
            "name": "MANAGER",
        },
    )

    assert response.status_code == 401


@pytest.mark.asyncio
async def test_regular_member_cannot_create_role(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    _, admin_token = await register_and_login(client)

    organization_id = await create_organization(
        client,
        admin_token,
    )

    member_user_id = await create_regular_member(
        client,
        db_session,
        organization_id,
    )

    # Retrieve the member's email through the authentication API.
    from app.models.user import User

    result = await db_session.execute(
        select(User).where(User.id == member_user_id)
    )
    member_user = result.scalar_one()

    login_response = await client.post(
        "/api/v1/auth/login",
        json={
            "email": member_user.email,
            "password": "StrongPassword123!",
        },
    )

    assert login_response.status_code == 200

    member_token = login_response.json()["access_token"]

    response = await client.post(
        f"/api/v1/organizations/{organization_id}/roles",
        headers={
            "Authorization": f"Bearer {member_token}",
        },
        json={
            "name": "MANAGER",
        },
    )

    assert response.status_code == 403


@pytest.mark.asyncio
async def test_create_duplicate_role_name(
    client: AsyncClient,
) -> None:
    _, access_token = await register_and_login(client)

    organization_id = await create_organization(
        client,
        access_token,
    )

    endpoint = f"/api/v1/organizations/{organization_id}/roles"
    headers = {
        "Authorization": f"Bearer {access_token}",
    }

    first_response = await client.post(
        endpoint,
        headers=headers,
        json={
            "name": "MANAGER",
        },
    )

    second_response = await client.post(
        endpoint,
        headers=headers,
        json={
            "name": "manager",
        },
    )

    assert first_response.status_code == 201
    assert second_response.status_code == 409


@pytest.mark.asyncio
async def test_get_organization_roles_success(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    _, access_token = await register_and_login(client)

    organization_id = await create_organization(
        client,
        access_token,
    )

    role = Role(
        organization_id=organization_id,
        name="MANAGER",
        description="Organization manager",
        is_system_role=False,
        is_active=True,
    )

    db_session.add(role)
    await db_session.flush()

    response = await client.get(
        f"/api/v1/organizations/{organization_id}/roles",
        headers={
            "Authorization": f"Bearer {access_token}",
        },
    )

    assert response.status_code == 200

    data = response.json()

    assert len(data) == 2
    assert any(item["name"] == "MANAGER" for item in data)
    assert any(
        item["name"] == "ORGANIZATION_ADMIN"
        for item in data
    )


@pytest.mark.asyncio
async def test_get_organization_roles_requires_admin(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    _, admin_token = await register_and_login(client)

    organization_id = await create_organization(
        client,
        admin_token,
    )

    member_user_id = await create_regular_member(
        client,
        db_session,
        organization_id,
    )

    from app.models.user import User

    result = await db_session.execute(
        select(User).where(User.id == member_user_id)
    )
    member_user = result.scalar_one()

    login_response = await client.post(
        "/api/v1/auth/login",
        json={
            "email": member_user.email,
            "password": "StrongPassword123!",
        },
    )

    member_token = login_response.json()["access_token"]

    response = await client.get(
        f"/api/v1/organizations/{organization_id}/roles",
        headers={
            "Authorization": f"Bearer {member_token}",
        },
    )

    assert response.status_code == 403


@pytest.mark.asyncio
async def test_update_role_success(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    _, access_token = await register_and_login(client)

    organization_id = await create_organization(
        client,
        access_token,
    )

    role = Role(
        organization_id=organization_id,
        name="MANAGER",
        description="Old description",
        is_system_role=False,
        is_active=True,
    )

    db_session.add(role)
    await db_session.flush()

    response = await client.patch(
        (
            f"/api/v1/organizations/{organization_id}"
            f"/roles/{role.id}"
        ),
        headers={
            "Authorization": f"Bearer {access_token}",
        },
        json={
            "name": "TEAM_LEAD",
            "description": "Team leader",
        },
    )

    assert response.status_code == 200

    data = response.json()

    assert data["name"] == "TEAM_LEAD"
    assert data["description"] == "Team leader"
    assert data["is_active"] is True


@pytest.mark.asyncio
async def test_update_role_rejects_other_organization_role(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    _, access_token = await register_and_login(client)

    organization_id = await create_organization(
        client,
        access_token,
    )

    other_organization = Organization(
        name="Other Role Organization",
        slug=f"other-role-org-{uuid4().hex[:10]}",
    )

    db_session.add(other_organization)
    await db_session.flush()

    foreign_role = Role(
        organization_id=other_organization.id,
        name="FOREIGN_ROLE",
        is_active=True,
    )

    db_session.add(foreign_role)
    await db_session.flush()

    response = await client.patch(
        (
            f"/api/v1/organizations/{organization_id}"
            f"/roles/{foreign_role.id}"
        ),
        headers={
            "Authorization": f"Bearer {access_token}",
        },
        json={
            "name": "UPDATED_ROLE",
        },
    )

    assert response.status_code == 403


@pytest.mark.asyncio
async def test_system_role_cannot_be_updated(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    _, access_token = await register_and_login(client)

    organization_id = await create_organization(
        client,
        access_token,
    )

    result = await db_session.execute(
        select(Role).where(
            Role.organization_id == organization_id,
            Role.name == "ORGANIZATION_ADMIN",
        )
    )

    admin_role = result.scalar_one()

    response = await client.patch(
        (
            f"/api/v1/organizations/{organization_id}"
            f"/roles/{admin_role.id}"
        ),
        headers={
            "Authorization": f"Bearer {access_token}",
        },
        json={
            "name": "NEW_ADMIN",
        },
    )

    assert response.status_code == 403
    assert response.json()["message"] == (
        "System roles cannot be modified"
    )


@pytest.mark.asyncio
async def test_update_role_rejects_empty_body(
    client: AsyncClient,
) -> None:
    _, access_token = await register_and_login(client)

    organization_id = await create_organization(
        client,
        access_token,
    )

    response = await client.patch(
        (
            f"/api/v1/organizations/{organization_id}"
            f"/roles/{uuid4()}"
        ),
        headers={
            "Authorization": f"Bearer {access_token}",
        },
        json={},
    )

    assert response.status_code == 422


@pytest.mark.asyncio
async def test_inactive_organization_rejects_role_access(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    _, access_token = await register_and_login(client)

    organization_id = await create_organization(
        client,
        access_token,
    )

    result = await db_session.execute(
        select(Organization).where(
            Organization.id == organization_id,
        )
    )

    organization = result.scalar_one()
    organization.is_active = False
    await db_session.flush()

    response = await client.get(
        f"/api/v1/organizations/{organization_id}/roles",
        headers={
            "Authorization": f"Bearer {access_token}",
        },
    )

    assert response.status_code == 403
