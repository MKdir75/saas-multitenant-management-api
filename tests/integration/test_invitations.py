from uuid import UUID, uuid4

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.membership import Membership
from app.models.role import Role


async def register_and_login(
    client: AsyncClient,
    email: str | None = None,
    email_prefix: str = "invitation",
) -> tuple[UUID, str, str]:
    if email is None:
        email = f"{email_prefix}_{uuid4().hex[:10]}@example.com"

    password = "StrongPassword123!"

    register_response = await client.post(
        "/api/v1/auth/register",
        json={
            "full_name": "Invitation Test User",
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

    access_token = login_response.json()["access_token"]

    return user_id, access_token, email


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
            "name": "Invitation Test Organization",
            "slug": f"invitation-{uuid4().hex[:10]}",
        },
    )

    assert response.status_code == 201

    return UUID(response.json()["id"])


async def create_test_role(
    db_session: AsyncSession,
    organization_id: UUID,
) -> Role:
    role = Role(
        organization_id=organization_id,
        name=f"INVITEE_{uuid4().hex[:8]}",
        description="Invitation test role",
        is_system_role=False,
        is_active=True,
    )

    db_session.add(role)
    await db_session.flush()

    return role


async def create_regular_member(
    client: AsyncClient,
    db_session: AsyncSession,
    organization_id: UUID,
) -> tuple[UUID, str]:
    user_id, access_token, _ = await register_and_login(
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

    membership = Membership(
        user_id=user_id,
        organization_id=organization_id,
        role_id=member_role.id,
        is_active=True,
    )

    db_session.add(membership)
    await db_session.flush()

    return user_id, access_token


def invitation_endpoint(organization_id: UUID) -> str:
    return f"/api/v1/organizations/{organization_id}/invitations"


def auth_headers(access_token: str) -> dict[str, str]:
    return {
        "Authorization": f"Bearer {access_token}",
    }


@pytest.mark.asyncio
async def test_create_invitation_success(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    _, access_token, _ = await register_and_login(client)

    organization_id = await create_organization(
        client,
        access_token,
    )

    role = await create_test_role(
        db_session,
        organization_id,
    )

    invitee_email = f"new_user_{uuid4().hex[:10]}@example.com"

    response = await client.post(
        invitation_endpoint(organization_id),
        headers=auth_headers(access_token),
        json={
            "email": invitee_email,
            "role_id": str(role.id),
        },
    )

    assert response.status_code == 201

    data = response.json()

    assert data["invitation"]["organization_id"] == str(organization_id)
    assert data["invitation"]["email"] == invitee_email
    assert data["invitation"]["role_id"] == str(role.id)
    assert data["invitation"]["status"] == "pending"
    assert data["invitation_token"]

    assert data["invitation_token"] != ""


@pytest.mark.asyncio
async def test_regular_member_cannot_create_invitation(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    _, admin_token, _ = await register_and_login(client)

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

    response = await client.post(
        invitation_endpoint(organization_id),
        headers=auth_headers(member_token),
        json={
            "email": f"new_user_{uuid4().hex[:10]}@example.com",
            "role_id": str(role.id),
        },
    )

    assert response.status_code == 403


@pytest.mark.asyncio
async def test_create_invitation_with_role_from_another_organization(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    _, admin_token, _ = await register_and_login(client)

    organization_id = await create_organization(
        client,
        admin_token,
    )

    _, second_admin_token, _ = await register_and_login(client)

    second_organization_id = await create_organization(
        client,
        second_admin_token,
    )

    foreign_role = await create_test_role(
        db_session,
        second_organization_id,
    )

    response = await client.post(
        invitation_endpoint(organization_id),
        headers=auth_headers(admin_token),
        json={
            "email": f"new_user_{uuid4().hex[:10]}@example.com",
            "role_id": str(foreign_role.id),
        },
    )

    assert response.status_code == 403


@pytest.mark.asyncio
async def test_get_organization_invitations(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    _, access_token, _ = await register_and_login(client)

    organization_id = await create_organization(
        client,
        access_token,
    )

    role = await create_test_role(
        db_session,
        organization_id,
    )

    endpoint = invitation_endpoint(organization_id)

    create_response = await client.post(
        endpoint,
        headers=auth_headers(access_token),
        json={
            "email": f"list_user_{uuid4().hex[:10]}@example.com",
            "role_id": str(role.id),
        },
    )

    assert create_response.status_code == 201

    response = await client.get(
        endpoint,
        headers=auth_headers(access_token),
    )

    assert response.status_code == 200

    data = response.json()

    assert len(data) == 1
    assert data[0]["organization_id"] == str(organization_id)
    assert data[0]["status"] == "pending"


@pytest.mark.asyncio
async def test_revoke_invitation_success(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    _, access_token, _ = await register_and_login(client)

    organization_id = await create_organization(
        client,
        access_token,
    )

    role = await create_test_role(
        db_session,
        organization_id,
    )

    create_response = await client.post(
        invitation_endpoint(organization_id),
        headers=auth_headers(access_token),
        json={
            "email": f"revoke_user_{uuid4().hex[:10]}@example.com",
            "role_id": str(role.id),
        },
    )

    assert create_response.status_code == 201

    invitation_id = create_response.json()["invitation"]["id"]

    response = await client.delete(
        f"{invitation_endpoint(organization_id)}/{invitation_id}",
        headers=auth_headers(access_token),
    )

    assert response.status_code == 200
    assert response.json()["status"] == "revoked"


@pytest.mark.asyncio
async def test_accept_invitation_success(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    _, admin_token, _ = await register_and_login(client)

    organization_id = await create_organization(
        client,
        admin_token,
    )

    role = await create_test_role(
        db_session,
        organization_id,
    )

    invitee_email = f"accepted_user_{uuid4().hex[:10]}@example.com"

    create_response = await client.post(
        invitation_endpoint(organization_id),
        headers=auth_headers(admin_token),
        json={
            "email": invitee_email,
            "role_id": str(role.id),
        },
    )

    assert create_response.status_code == 201

    invitation_token = create_response.json()["invitation_token"]

    invitee_id, invitee_token, _ = await register_and_login(
        client,
        email=invitee_email,
    )

    response = await client.post(
        "/api/v1/invitations/accept",
        headers=auth_headers(invitee_token),
        json={
            "token": invitation_token,
        },
    )

    assert response.status_code == 200

    data = response.json()

    assert data["message"] == "Invitation accepted successfully"
    assert data["membership"]["user_id"] == str(invitee_id)
    assert data["membership"]["organization_id"] == str(organization_id)
    assert data["membership"]["role_id"] == str(role.id)

    membership_result = await db_session.execute(
        select(Membership).where(
            Membership.user_id == invitee_id,
            Membership.organization_id == organization_id,
        )
    )

    membership = membership_result.scalar_one_or_none()

    assert membership is not None
    assert membership.role_id == role.id


@pytest.mark.asyncio
async def test_different_email_cannot_accept_invitation(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    _, admin_token, _ = await register_and_login(client)

    organization_id = await create_organization(
        client,
        admin_token,
    )

    role = await create_test_role(
        db_session,
        organization_id,
    )

    invitee_email = f"intended_user_{uuid4().hex[:10]}@example.com"

    create_response = await client.post(
        invitation_endpoint(organization_id),
        headers=auth_headers(admin_token),
        json={
            "email": invitee_email,
            "role_id": str(role.id),
        },
    )

    assert create_response.status_code == 201

    invitation_token = create_response.json()["invitation_token"]

    _, wrong_user_token, _ = await register_and_login(
        client,
        email=f"wrong_user_{uuid4().hex[:10]}@example.com",
    )

    response = await client.post(
        "/api/v1/invitations/accept",
        headers=auth_headers(wrong_user_token),
        json={
            "token": invitation_token,
        },
    )

    assert response.status_code == 403
