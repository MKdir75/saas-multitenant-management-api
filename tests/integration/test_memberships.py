from uuid import UUID, uuid4

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.audit_log import AuditLog
from app.models.membership import Membership
from app.models.organization import Organization
from app.models.role import Role
from app.models.user import User
from app.services.audit_log import AuditLogService


async def register_and_login(
    client: AsyncClient,
    email_prefix: str = "membership_user",
) -> tuple[User, str]:
    email = f"{email_prefix}_{uuid4().hex[:10]}@example.com"
    password = "StrongPassword123!"

    register_response = await client.post(
        "/api/v1/auth/register",
        json={
            "full_name": "Membership Test User",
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

    user_data = register_response.json()
    token_data = login_response.json()

    return (
        User(
            id=UUID(user_data["id"]),
            full_name=user_data["full_name"],
            email=user_data["email"],
        ),
        token_data["access_token"],
    )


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
            "name": "Membership Test Organization",
            "slug": f"membership-org-{uuid4().hex[:10]}",
            "description": "Membership integration test",
        },
    )

    assert response.status_code == 201

    return UUID(response.json()["id"])


async def create_organization_member(
    client: AsyncClient,
    db_session: AsyncSession,
    organization_id: UUID,
) -> tuple[UUID, UUID]:
    email = f"member_{uuid4().hex[:10]}@example.com"

    register_response = await client.post(
        "/api/v1/auth/register",
        json={
            "full_name": "Regular Organization Member",
            "email": email,
            "password": "StrongPassword123!",
        },
    )

    assert register_response.status_code == 201

    user_id = UUID(register_response.json()["id"])

    role = Role(
        organization_id=organization_id,
        name="MEMBER",
        description="Regular organization member",
        is_system_role=False,
        is_active=True,
    )

    db_session.add(role)
    await db_session.flush()

    membership = Membership(
        user_id=user_id,
        organization_id=organization_id,
        role_id=role.id,
        is_active=True,
    )

    db_session.add(membership)
    await db_session.flush()

    return membership.id, role.id


@pytest.mark.asyncio
async def test_get_my_memberships_success(
    client: AsyncClient,
) -> None:
    _, access_token = await register_and_login(client)

    organization_id = await create_organization(
        client,
        access_token,
    )

    response = await client.get(
        "/api/v1/memberships/me",
        headers={
            "Authorization": f"Bearer {access_token}",
        },
    )

    assert response.status_code == 200

    data = response.json()

    assert len(data) == 1
    assert data[0]["organization_id"] == str(organization_id)
    assert data[0]["is_active"] is True


@pytest.mark.asyncio
async def test_get_my_memberships_without_token(
    client: AsyncClient,
) -> None:
    response = await client.get(
        "/api/v1/memberships/me",
    )

    assert response.status_code == 401


@pytest.mark.asyncio
async def test_get_organization_members_as_admin(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    _, access_token = await register_and_login(client)

    organization_id = await create_organization(
        client,
        access_token,
    )

    await create_organization_member(
        client,
        db_session,
        organization_id,
    )

    response = await client.get(
        f"/api/v1/memberships/organizations/{organization_id}/members",
        headers={
            "Authorization": f"Bearer {access_token}",
        },
    )

    assert response.status_code == 200
    assert len(response.json()) == 2


@pytest.mark.asyncio
async def test_regular_member_cannot_list_organization_members(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    _, admin_token = await register_and_login(client)

    organization_id = await create_organization(
        client,
        admin_token,
    )

    member_id, _ = await create_organization_member(
        client,
        db_session,
        organization_id,
    )

    member_result = await db_session.execute(
        select(Membership).where(
            Membership.id == member_id,
        )
    )

    member = member_result.scalar_one()

    user_result = await db_session.execute(
        select(User).where(
            User.id == member.user_id,
        )
    )

    member_user = user_result.scalar_one()

    login_response = await client.post(
        "/api/v1/auth/login",
        json={
            "email": member_user.email,
            "password": "StrongPassword123!",
        },
    )

    assert login_response.status_code == 200

    member_token = login_response.json()["access_token"]

    response = await client.get(
        f"/api/v1/memberships/organizations/{organization_id}/members",
        headers={
            "Authorization": f"Bearer {member_token}",
        },
    )

    assert response.status_code == 403


@pytest.mark.asyncio
async def test_update_member_role_success(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    _, admin_token = await register_and_login(client)

    organization_id = await create_organization(
        client,
        admin_token,
    )

    membership_id, _ = await create_organization_member(
        client,
        db_session,
        organization_id,
    )

    new_role = Role(
        organization_id=organization_id,
        name="MANAGER",
        description="Organization manager",
        is_active=True,
    )

    db_session.add(new_role)
    await db_session.flush()

    response = await client.patch(
        (
            f"/api/v1/memberships/organizations/{organization_id}"
            f"/members/{membership_id}/role"
        ),
        headers={
            "Authorization": f"Bearer {admin_token}",
        },
        json={
            "role_id": str(new_role.id),
        },
    )

    assert response.status_code == 200
    assert response.json()["role_id"] == str(new_role.id)

    membership_result = await db_session.execute(
        select(Membership).where(
            Membership.id == membership_id,
        )
    )
    membership = membership_result.scalar_one()

    audit_result = await db_session.execute(
        select(AuditLog).where(
            AuditLog.organization_id == organization_id,
            AuditLog.action == "membership.role_updated",
            AuditLog.resource_id == str(membership_id),
        )
    )

    audit_log = audit_result.scalar_one()

    assert audit_log.actor_id is not None
    assert audit_log.organization_id == organization_id
    assert audit_log.resource_type == "membership"
    assert audit_log.resource_id == str(membership_id)
    assert audit_log.details == {
        "user_id": str(membership.user_id),
        "old_role": "MEMBER",
        "new_role": "MANAGER",
    }


@pytest.mark.asyncio
async def test_update_member_role_rejects_other_organization_role(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    _, admin_token = await register_and_login(client)

    organization_id = await create_organization(
        client,
        admin_token,
    )

    membership_id, _ = await create_organization_member(
        client,
        db_session,
        organization_id,
    )

    other_organization = Organization(
        name="Other Organization",
        slug=f"other-org-{uuid4().hex[:10]}",
    )

    db_session.add(other_organization)
    await db_session.flush()

    other_role = Role(
        organization_id=other_organization.id,
        name="OTHER_ROLE",
        is_active=True,
    )

    db_session.add(other_role)
    await db_session.flush()

    response = await client.patch(
        (
            f"/api/v1/memberships/organizations/{organization_id}"
            f"/members/{membership_id}/role"
        ),
        headers={
            "Authorization": f"Bearer {admin_token}",
        },
        json={
            "role_id": str(other_role.id),
        },
    )

    assert response.status_code == 403


@pytest.mark.asyncio
async def test_admin_cannot_change_own_role(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    _, admin_token = await register_and_login(client)

    organization_id = await create_organization(
        client,
        admin_token,
    )

    membership_result = await db_session.execute(
        select(Membership).where(
            Membership.organization_id == organization_id,
        )
    )

    admin_membership = membership_result.scalar_one()

    member_role = Role(
        organization_id=organization_id,
        name="MEMBER",
        is_active=True,
    )

    db_session.add(member_role)
    await db_session.flush()

    response = await client.patch(
        (
            f"/api/v1/memberships/organizations/{organization_id}"
            f"/members/{admin_membership.id}/role"
        ),
        headers={
            "Authorization": f"Bearer {admin_token}",
        },
        json={
            "role_id": str(member_role.id),
        },
    )

    assert response.status_code == 403
    assert response.json()["message"] == "You cannot change your own role"


@pytest.mark.asyncio
async def test_admin_cannot_demote_own_role(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    _, admin_token = await register_and_login(client)

    organization_id = await create_organization(
        client,
        admin_token,
    )

    membership_result = await db_session.execute(
        select(Membership).where(
            Membership.organization_id == organization_id,
        )
    )

    admin_membership = membership_result.scalar_one()

    member_role = Role(
        organization_id=organization_id,
        name="MEMBER",
        is_active=True,
    )

    db_session.add(member_role)
    await db_session.flush()

    response = await client.patch(
        (
            f"/api/v1/memberships/organizations/{organization_id}"
            f"/members/{admin_membership.id}/role"
        ),
        headers={
            "Authorization": f"Bearer {admin_token}",
        },
        json={
            "role_id": str(member_role.id),
        },
    )

    assert response.status_code == 403
    assert response.json()["message"] == "You cannot change your own role"


@pytest.mark.asyncio
async def test_deactivate_member_success(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    _, admin_token = await register_and_login(client)

    organization_id = await create_organization(
        client,
        admin_token,
    )

    membership_id, _ = await create_organization_member(
        client,
        db_session,
        organization_id,
    )

    response = await client.delete(
        (
            f"/api/v1/memberships/organizations/{organization_id}"
            f"/members/{membership_id}"
        ),
        headers={
            "Authorization": f"Bearer {admin_token}",
        },
    )

    assert response.status_code == 200
    assert response.json()["is_active"] is False

    membership_result = await db_session.execute(
        select(Membership).where(
            Membership.id == membership_id,
        )
    )

    membership = membership_result.scalar_one()

    assert membership.is_active is False

    audit_result = await db_session.execute(
        select(AuditLog).where(
            AuditLog.organization_id == organization_id,
            AuditLog.action == "membership.deactivated",
            AuditLog.resource_id == str(membership_id),
        )
    )

    audit_log = audit_result.scalar_one()

    assert audit_log.actor_id is not None
    assert audit_log.organization_id == organization_id
    assert audit_log.resource_type == "membership"
    assert audit_log.resource_id == str(membership_id)
    assert audit_log.details == {
        "user_id": str(membership.user_id),
        "role": "MEMBER",
    }


@pytest.mark.asyncio
async def test_admin_cannot_deactivate_own_membership(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    _, admin_token = await register_and_login(client)

    organization_id = await create_organization(
        client,
        admin_token,
    )

    membership_result = await db_session.execute(
        select(Membership).where(
            Membership.organization_id == organization_id,
        )
    )

    admin_membership = membership_result.scalar_one()

    response = await client.delete(
        (
            f"/api/v1/memberships/organizations/{organization_id}"
            f"/members/{admin_membership.id}"
        ),
        headers={
            "Authorization": f"Bearer {admin_token}",
        },
    )

    assert response.status_code == 403
    assert response.json()["message"] == (
        "You cannot deactivate your own membership"
    )


@pytest.mark.asyncio
async def test_cannot_modify_membership_from_another_organization(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    _, admin_token = await register_and_login(client)

    organization_id = await create_organization(
        client,
        admin_token,
    )

    other_organization = Organization(
        name="Another Organization",
        slug=f"another-org-{uuid4().hex[:10]}",
    )

    db_session.add(other_organization)
    await db_session.flush()

    foreign_membership_id, _ = await create_organization_member(
        client,
        db_session,
        other_organization.id,
    )

    response = await client.delete(
        (
            f"/api/v1/memberships/organizations/{organization_id}"
            f"/members/{foreign_membership_id}"
        ),
        headers={
            "Authorization": f"Bearer {admin_token}",
        },
    )

    assert response.status_code == 404


@pytest.mark.asyncio
async def test_update_member_role_rolls_back_when_audit_fails(
    client: AsyncClient,
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _, admin_token = await register_and_login(client)

    organization_id = await create_organization(
        client,
        admin_token,
    )

    membership_id, _ = await create_organization_member(
        client,
        db_session,
        organization_id,
    )

    membership_result = await db_session.execute(
        select(Membership).where(
            Membership.id == membership_id,
        )
    )
    membership = membership_result.scalar_one()

    original_role_id = membership.role_id

    new_role = Role(
        organization_id=organization_id,
        name="MANAGER",
        description="Organization manager",
        is_active=True,
    )

    db_session.add(new_role)
    await db_session.flush()

    # Preserve setup data before the API operation.
    await db_session.commit()

    async def fail_record_event(
        self: AuditLogService,
        **kwargs: object,
    ) -> None:
        raise RuntimeError("Simulated audit logging failure")

    monkeypatch.setattr(
        AuditLogService,
        "record_event",
        fail_record_event,
    )

    with pytest.raises(
        RuntimeError,
        match="Simulated audit logging failure",
    ):
        await client.patch(
            (
                f"/api/v1/memberships/organizations/{organization_id}"
                f"/members/{membership_id}/role"
            ),
            headers={
                "Authorization": f"Bearer {admin_token}",
            },
            json={
                "role_id": str(new_role.id),
            },
        )

    membership_result = await db_session.execute(
        select(Membership).where(
            Membership.id == membership_id,
        )
    )

    membership_after_rollback = membership_result.scalar_one()

    assert membership_after_rollback.role_id == original_role_id

    audit_result = await db_session.execute(
        select(AuditLog).where(
            AuditLog.organization_id == organization_id,
            AuditLog.action == "membership.role_updated",
            AuditLog.resource_id == str(membership_id),
        )
    )

    assert audit_result.scalar_one_or_none() is None


@pytest.mark.asyncio
async def test_deactivate_member_rolls_back_when_audit_fails(
    client: AsyncClient,
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _, admin_token = await register_and_login(client)

    organization_id = await create_organization(
        client,
        admin_token,
    )

    membership_id, _ = await create_organization_member(
        client,
        db_session,
        organization_id,
    )

    membership_result = await db_session.execute(
        select(Membership).where(
            Membership.id == membership_id,
        )
    )

    membership = membership_result.scalar_one()

    assert membership.is_active is True

    # Preserve setup data before the API operation.
    await db_session.commit()

    async def fail_record_event(
        self: AuditLogService,
        **kwargs: object,
    ) -> None:
        raise RuntimeError("Simulated audit logging failure")

    monkeypatch.setattr(
        AuditLogService,
        "record_event",
        fail_record_event,
    )

    with pytest.raises(
        RuntimeError,
        match="Simulated audit logging failure",
    ):
        await client.delete(
            (
                f"/api/v1/memberships/organizations/{organization_id}"
                f"/members/{membership_id}"
            ),
            headers={
                "Authorization": f"Bearer {admin_token}",
            },
        )

    membership_result = await db_session.execute(
        select(Membership).where(
            Membership.id == membership_id,
        )
    )

    membership_after_rollback = membership_result.scalar_one()

    assert membership_after_rollback.is_active is True

    audit_result = await db_session.execute(
        select(AuditLog).where(
            AuditLog.organization_id == organization_id,
            AuditLog.action == "membership.deactivated",
            AuditLog.resource_id == str(membership_id),
        )
    )

    assert audit_result.scalar_one_or_none() is None
