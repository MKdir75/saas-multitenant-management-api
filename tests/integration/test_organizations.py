from uuid import uuid4

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.audit_log import AuditLog
from app.models.membership import Membership
from app.models.organization import Organization
from app.models.role import Role
from app.models.user import User
from app.schemas.organization import OrganizationCreate
from app.services.organization import OrganizationService


async def register_and_login(
    client: AsyncClient,
) -> tuple[dict, str, str]:
    email = f"org_user_{uuid4().hex[:10]}@example.com"
    password = "StrongPassword123!"

    register_response = await client.post(
        "/api/v1/auth/register",
        json={
            "full_name": "Organization Test User",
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

    data = login_response.json()

    return data, data["access_token"], email


@pytest.mark.asyncio
async def test_create_organization_success(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    _, access_token, email = await register_and_login(client)

    slug = f"test-org-{uuid4().hex[:10]}"

    response = await client.post(
        "/api/v1/organizations/",
        headers={
            "Authorization": f"Bearer {access_token}",
        },
        json={
            "name": "Test Organization",
            "slug": slug,
            "description": "Organization integration test",
        },
    )

    assert response.status_code == 201

    data = response.json()

    assert data["id"] is not None
    assert data["name"] == "Test Organization"
    assert data["slug"] == slug
    assert data["description"] == (
        "Organization integration test"
    )
    assert data["is_active"] is True

    organization_result = await db_session.execute(
        select(Organization).where(
            Organization.slug == slug,
        )
    )

    organization = organization_result.scalar_one()

    user_result = await db_session.execute(
        select(User).where(
            User.email == email,
        )
    )

    user = user_result.scalar_one()

    role_result = await db_session.execute(
        select(Role).where(
            Role.organization_id == organization.id,
            Role.name == "ORGANIZATION_ADMIN",
        )
    )

    admin_role = role_result.scalar_one()

    membership_result = await db_session.execute(
        select(Membership).where(
            Membership.user_id == user.id,
            Membership.organization_id == organization.id,
            Membership.role_id == admin_role.id,
        )
    )

    membership = membership_result.scalar_one()

    assert admin_role.is_system_role is True
    assert admin_role.is_active is True
    assert membership.is_active is True

    audit_result = await db_session.execute(
        select(AuditLog).where(
            AuditLog.organization_id == organization.id,
            AuditLog.action == "organization.created",
        )
    )

    audit_log = audit_result.scalar_one()

    assert audit_log.actor_id == user.id
    assert audit_log.organization_id == organization.id
    assert audit_log.resource_type == "organization"
    assert audit_log.resource_id == str(organization.id)
    assert audit_log.details == {
        "name": "Test Organization",
        "slug": slug,
    }


@pytest.mark.asyncio
async def test_create_organization_without_token(
    client: AsyncClient,
) -> None:
    response = await client.post(
        "/api/v1/organizations/",
        json={
            "name": "Unauthorized Organization",
            "slug": f"unauthorized-{uuid4().hex[:10]}",
        },
    )

    assert response.status_code == 401


@pytest.mark.asyncio
async def test_create_organization_invalid_slug(
    client: AsyncClient,
) -> None:
    _, access_token, _ = await register_and_login(client)

    response = await client.post(
        "/api/v1/organizations/",
        headers={
            "Authorization": f"Bearer {access_token}",
        },
        json={
            "name": "Invalid Slug Organization",
            "slug": "Invalid Slug!",
        },
    )

    assert response.status_code == 422


@pytest.mark.asyncio
async def test_create_organization_duplicate_slug(
    client: AsyncClient,
) -> None:
    _, access_token, _ = await register_and_login(client)

    slug = f"duplicate-org-{uuid4().hex[:10]}"

    payload = {
        "name": "First Organization",
        "slug": slug,
    }

    first_response = await client.post(
        "/api/v1/organizations/",
        headers={
            "Authorization": f"Bearer {access_token}",
        },
        json=payload,
    )

    second_response = await client.post(
        "/api/v1/organizations/",
        headers={
            "Authorization": f"Bearer {access_token}",
        },
        json={
            **payload,
            "name": "Second Organization",
        },
    )

    assert first_response.status_code == 201
    assert second_response.status_code == 409
    assert second_response.json()["success"] is False


@pytest.mark.asyncio
async def test_organization_and_audit_log_rollback_together(
    client: AsyncClient,
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _, _, email = await register_and_login(client)

    user_result = await db_session.execute(
        select(User).where(
            User.email == email,
        )
    )

    user = user_result.scalar_one()

    slug = f"rollback-org-{uuid4().hex[:10]}"

    async def fail_commit() -> None:
        raise RuntimeError("Simulated commit failure")

    monkeypatch.setattr(
        db_session,
        "commit",
        fail_commit,
    )

    organization_service = OrganizationService(db_session)

    with pytest.raises(
        RuntimeError,
        match="Simulated commit failure",
    ):
        await organization_service.create_organization(
            current_user=user,
            organization_data=OrganizationCreate(
                name="Rollback Organization",
                slug=slug,
                description="Testing transaction rollback",
            ),
        )

    organization_result = await db_session.execute(
        select(Organization).where(
            Organization.slug == slug,
        )
    )

    audit_result = await db_session.execute(
        select(AuditLog).where(
            AuditLog.action == "organization.created",
            AuditLog.resource_type == "organization",
            AuditLog.resource_id.is_not(None),
        )
    )

    audit_logs = audit_result.scalars().all()

    assert organization_result.scalar_one_or_none() is None

    assert not any(
        log.resource_id == str(log.id)
        for log in audit_logs
    )

    assert not any(
        log.details
        and log.details.get("slug") == slug
        for log in audit_logs
    )
