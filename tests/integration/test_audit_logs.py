from uuid import UUID, uuid4

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.audit_log import AuditLog


async def register_and_login(
    client: AsyncClient,
    prefix: str = "audit_user",
) -> tuple[dict, str]:
    email = f"{prefix}_{uuid4().hex[:10]}@example.com"
    password = "StrongPassword123!"

    register_response = await client.post(
        "/api/v1/auth/register",
        json={
            "full_name": "Audit Test User",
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

    return data, data["access_token"]


async def create_organization(
    client: AsyncClient,
    access_token: str,
) -> dict:
    response = await client.post(
        "/api/v1/organizations/",
        headers={
            "Authorization": f"Bearer {access_token}",
        },
        json={
            "name": "Audit Test Organization",
            "slug": f"audit-org-{uuid4().hex[:10]}",
        },
    )

    assert response.status_code == 201

    return response.json()


async def create_audit_log(
    db_session: AsyncSession,
    *,
    organization_id: UUID,
    action: str = "member.created",
    resource_type: str = "membership",
    resource_id: str | None = None,
    details: dict | None = None,
) -> AuditLog:
    log = AuditLog(
        organization_id=organization_id,
        action=action,
        resource_type=resource_type,
        resource_id=resource_id or str(uuid4()),
        details=details or {},
    )

    db_session.add(log)
    await db_session.flush()
    await db_session.refresh(log)

    return log


@pytest.mark.asyncio
async def test_get_organization_audit_logs_success(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    _, access_token = await register_and_login(client)

    organization = await create_organization(
        client,
        access_token,
    )

    log = await create_audit_log(
        db_session,
        organization_id=UUID(organization["id"]),
        action="member.created",
        resource_type="membership",
        resource_id="membership-123",
        details={
            "role": "MEMBER",
        },
    )

    response = await client.get(
        f"/api/v1/organizations/{organization['id']}/audit-logs",
        headers={
            "Authorization": f"Bearer {access_token}",
        },
    )

    assert response.status_code == 200

    data = response.json()

    assert len(data) == 2

    created_log = next(
        item for item in data
        if item["action"] == "member.created"
    )

    assert created_log["id"] == str(log.id)
    assert created_log["organization_id"] == organization["id"]
    assert created_log["action"] == "member.created"
    assert created_log["resource_type"] == "membership"
    assert created_log["resource_id"] == "membership-123"
    assert created_log["details"] == {"role": "MEMBER"}

    assert any(
        item["action"] == "organization.created"
        for item in data
    )


@pytest.mark.asyncio
async def test_get_organization_audit_logs_includes_automatic_creation_event(
    client: AsyncClient,
) -> None:
    _, access_token = await register_and_login(client)

    organization = await create_organization(
        client,
        access_token,
    )

    response = await client.get(
        f"/api/v1/organizations/{organization['id']}/audit-logs",
        headers={
            "Authorization": f"Bearer {access_token}",
        },
    )

    assert response.status_code == 200

    data = response.json()

    assert len(data) == 1
    assert data[0]["organization_id"] == organization["id"]
    assert data[0]["action"] == "organization.created"
    assert data[0]["resource_type"] == "organization"
    assert data[0]["resource_id"] == organization["id"]


@pytest.mark.asyncio
async def test_get_organization_audit_logs_without_token(
    client: AsyncClient,
) -> None:
    response = await client.get(
        f"/api/v1/organizations/{uuid4()}/audit-logs",
    )

    assert response.status_code == 401


@pytest.mark.asyncio
async def test_get_organization_audit_logs_as_non_member(
    client: AsyncClient,
) -> None:
    _, owner_token = await register_and_login(
        client,
        prefix="audit_owner",
    )

    organization = await create_organization(
        client,
        owner_token,
    )

    _, outsider_token = await register_and_login(
        client,
        prefix="audit_outsider",
    )

    response = await client.get(
        f"/api/v1/organizations/{organization['id']}/audit-logs",
        headers={
            "Authorization": f"Bearer {outsider_token}",
        },
    )

    assert response.status_code == 403


@pytest.mark.asyncio
async def test_get_organization_audit_logs_organization_not_found(
    client: AsyncClient,
) -> None:
    _, access_token = await register_and_login(client)

    response = await client.get(
        f"/api/v1/organizations/{uuid4()}/audit-logs",
        headers={
            "Authorization": f"Bearer {access_token}",
        },
    )

    assert response.status_code == 404


@pytest.mark.asyncio
async def test_get_organization_audit_logs_pagination(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    _, access_token = await register_and_login(client)

    organization = await create_organization(
        client,
        access_token,
    )

    for index in range(3):
        await create_audit_log(
            db_session,
            organization_id=UUID(organization["id"]),
            action=f"test.action.{index}",
        )

    response = await client.get(
        (
            f"/api/v1/organizations/{organization['id']}"
            "/audit-logs?offset=0&limit=1"
        ),
        headers={
            "Authorization": f"Bearer {access_token}",
        },
    )

    assert response.status_code == 200
    assert len(response.json()) == 1


@pytest.mark.asyncio
async def test_get_organization_audit_logs_tenant_isolation(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    _, first_token = await register_and_login(
        client,
        prefix="audit_first",
    )

    first_organization = await create_organization(
        client,
        first_token,
    )

    _, second_token = await register_and_login(
        client,
        prefix="audit_second",
    )

    second_organization = await create_organization(
        client,
        second_token,
    )

    await create_audit_log(
        db_session,
        organization_id=UUID(first_organization["id"]),
        action="first.organization.action",
    )

    await create_audit_log(
        db_session,
        organization_id=UUID(second_organization["id"]),
        action="second.organization.action",
    )

    response = await client.get(
        f"/api/v1/organizations/{first_organization['id']}/audit-logs",
        headers={
            "Authorization": f"Bearer {first_token}",
        },
    )

    assert response.status_code == 200

    data = response.json()

    assert len(data) == 2

    assert all(
        item["organization_id"] == first_organization["id"]
        for item in data
    )

    actions = {item["action"] for item in data}

    assert actions == {
        "organization.created",
        "first.organization.action",
    }

    assert "second.organization.action" not in actions


@pytest.mark.asyncio
async def test_get_organization_audit_logs_invalid_pagination(
    client: AsyncClient,
) -> None:
    _, access_token = await register_and_login(client)

    organization = await create_organization(
        client,
        access_token,
    )

    response = await client.get(
        (
            f"/api/v1/organizations/{organization['id']}"
            "/audit-logs?offset=-1"
        ),
        headers={
            "Authorization": f"Bearer {access_token}",
        },
    )

    assert response.status_code == 422
