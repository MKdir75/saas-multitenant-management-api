from decimal import Decimal
from uuid import uuid4

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.constants import UsageMetric
from app.models.plan import Plan
from app.models.usage_record import UsageRecord


async def register_and_login(
    client: AsyncClient,
    prefix: str = "usage_user",
) -> tuple[dict, str]:
    email = f"{prefix}_{uuid4().hex[:10]}@example.com"
    password = "StrongPassword123!"

    register_response = await client.post(
        "/api/v1/auth/register",
        json={
            "full_name": "Usage Test User",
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
            "name": "Usage Test Organization",
            "slug": f"usage-org-{uuid4().hex[:10]}",
        },
    )

    assert response.status_code == 201

    return response.json()


async def create_plan(
    db_session: AsyncSession,
) -> Plan:
    plan = Plan(
        name=f"Usage Test Plan {uuid4().hex[:8]}",
        code=f"usage-plan-{uuid4().hex[:10]}",
        description="Usage integration test plan",
        price=Decimal("29.99"),
        currency="USD",
        billing_interval="monthly",
        max_users=10,
        max_storage_mb=2048,
        max_api_requests=20000,
        is_active=True,
    )

    db_session.add(plan)
    await db_session.flush()
    await db_session.refresh(plan)

    return plan


async def create_usage_context(
    client: AsyncClient,
    db_session: AsyncSession,
) -> tuple[str, dict, Plan, dict]:
    _, access_token = await register_and_login(client)

    organization = await create_organization(
        client,
        access_token,
    )

    plan = await create_plan(db_session)

    subscription_response = await client.post(
        f"/api/v1/organizations/{organization['id']}/subscriptions",
        headers={
            "Authorization": f"Bearer {access_token}",
        },
        json={
            "plan_id": str(plan.id),
        },
    )

    assert subscription_response.status_code == 201

    subscription = subscription_response.json()

    return access_token, organization, plan, subscription


async def create_usage_record(
    db_session: AsyncSession,
    *,
    organization_id,
    subscription: dict,
    metric: UsageMetric,
    quantity: int,
) -> UsageRecord:
    from datetime import datetime

    record = UsageRecord(
        organization_id=organization_id,
        metric=metric.value,
        quantity=quantity,
        period_start=datetime.fromisoformat(
            subscription["current_period_start"]
        ),
        period_end=datetime.fromisoformat(
            subscription["current_period_end"]
        ),
    )

    db_session.add(record)
    await db_session.flush()
    await db_session.refresh(record)

    return record


@pytest.mark.asyncio
async def test_get_usage_summary_success(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    access_token, organization, plan, subscription = (
        await create_usage_context(client, db_session)
    )

    response = await client.get(
        f"/api/v1/organizations/{organization['id']}/usage",
        headers={
            "Authorization": f"Bearer {access_token}",
        },
    )

    assert response.status_code == 200

    data = response.json()

    assert data["organization_id"] == organization["id"]
    assert data["subscription_id"] == subscription["id"]
    assert data["plan_name"] == plan.name

    assert len(data["metrics"]) == 3

    metrics = {
        item["metric"]: item
        for item in data["metrics"]
    }

    assert metrics["users"]["current_usage"] == 0
    assert metrics["users"]["limit"] == 10
    assert metrics["users"]["remaining"] == 10

    assert metrics["storage"]["current_usage"] == 0
    assert metrics["storage"]["limit"] == 2048

    assert metrics["api_requests"]["current_usage"] == 0
    assert metrics["api_requests"]["limit"] == 20000


@pytest.mark.asyncio
async def test_get_usage_summary_with_existing_usage(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    access_token, organization, _, subscription = (
        await create_usage_context(client, db_session)
    )

    await create_usage_record(
        db_session,
        organization_id=organization["id"],
        subscription=subscription,
        metric=UsageMetric.USERS,
        quantity=4,
    )

    await create_usage_record(
        db_session,
        organization_id=organization["id"],
        subscription=subscription,
        metric=UsageMetric.STORAGE,
        quantity=512,
    )

    await create_usage_record(
        db_session,
        organization_id=organization["id"],
        subscription=subscription,
        metric=UsageMetric.API_REQUESTS,
        quantity=5000,
    )

    response = await client.get(
        f"/api/v1/organizations/{organization['id']}/usage",
        headers={
            "Authorization": f"Bearer {access_token}",
        },
    )

    assert response.status_code == 200

    metrics = {
        item["metric"]: item
        for item in response.json()["metrics"]
    }

    assert metrics["users"]["current_usage"] == 4
    assert metrics["users"]["remaining"] == 6
    assert metrics["users"]["usage_percentage"] == 40.0

    assert metrics["storage"]["current_usage"] == 512
    assert metrics["storage"]["remaining"] == 1536

    assert metrics["api_requests"]["current_usage"] == 5000
    assert metrics["api_requests"]["remaining"] == 15000


@pytest.mark.asyncio
async def test_get_usage_summary_without_token(
    client: AsyncClient,
) -> None:
    response = await client.get(
        f"/api/v1/organizations/{uuid4()}/usage",
    )

    assert response.status_code == 401


@pytest.mark.asyncio
async def test_get_usage_summary_without_subscription(
    client: AsyncClient,
) -> None:
    _, access_token = await register_and_login(client)

    organization = await create_organization(
        client,
        access_token,
    )

    response = await client.get(
        f"/api/v1/organizations/{organization['id']}/usage",
        headers={
            "Authorization": f"Bearer {access_token}",
        },
    )

    assert response.status_code == 404


@pytest.mark.asyncio
async def test_get_usage_summary_as_non_member(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    _, owner_token = await register_and_login(
        client,
        prefix="usage_owner",
    )

    organization = await create_organization(
        client,
        owner_token,
    )

    plan = await create_plan(db_session)

    subscription_response = await client.post(
        f"/api/v1/organizations/{organization['id']}/subscriptions",
        headers={
            "Authorization": f"Bearer {owner_token}",
        },
        json={
            "plan_id": str(plan.id),
        },
    )

    assert subscription_response.status_code == 201

    _, outsider_token = await register_and_login(
        client,
        prefix="usage_outsider",
    )

    response = await client.get(
        f"/api/v1/organizations/{organization['id']}/usage",
        headers={
            "Authorization": f"Bearer {outsider_token}",
        },
    )

    assert response.status_code == 403


@pytest.mark.asyncio
async def test_get_usage_history_empty(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    access_token, organization, _, _ = (
        await create_usage_context(client, db_session)
    )

    response = await client.get(
        f"/api/v1/organizations/{organization['id']}/usage/history",
        headers={
            "Authorization": f"Bearer {access_token}",
        },
    )

    assert response.status_code == 200
    assert response.json() == []


@pytest.mark.asyncio
async def test_get_usage_history_success(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    access_token, organization, _, subscription = (
        await create_usage_context(client, db_session)
    )

    await create_usage_record(
        db_session,
        organization_id=organization["id"],
        subscription=subscription,
        metric=UsageMetric.USERS,
        quantity=5,
    )

    await create_usage_record(
        db_session,
        organization_id=organization["id"],
        subscription=subscription,
        metric=UsageMetric.STORAGE,
        quantity=1024,
    )

    response = await client.get(
        f"/api/v1/organizations/{organization['id']}/usage/history",
        headers={
            "Authorization": f"Bearer {access_token}",
        },
    )

    assert response.status_code == 200

    data = response.json()

    assert len(data) == 2

    returned_metrics = {
        record["metric"]
        for record in data
    }

    assert returned_metrics == {"users", "storage"}


@pytest.mark.asyncio
async def test_get_usage_history_filter_by_metric(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    access_token, organization, _, subscription = (
        await create_usage_context(client, db_session)
    )

    await create_usage_record(
        db_session,
        organization_id=organization["id"],
        subscription=subscription,
        metric=UsageMetric.USERS,
        quantity=5,
    )

    await create_usage_record(
        db_session,
        organization_id=organization["id"],
        subscription=subscription,
        metric=UsageMetric.STORAGE,
        quantity=1024,
    )

    response = await client.get(
        (
            f"/api/v1/organizations/{organization['id']}"
            "/usage/history?metric=users"
        ),
        headers={
            "Authorization": f"Bearer {access_token}",
        },
    )

    assert response.status_code == 200

    data = response.json()

    assert len(data) == 1
    assert data[0]["metric"] == "users"
    assert data[0]["quantity"] == 5


@pytest.mark.asyncio
async def test_get_usage_history_pagination(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    access_token, organization, _, subscription = (
        await create_usage_context(client, db_session)
    )

    await create_usage_record(
        db_session,
        organization_id=organization["id"],
        subscription=subscription,
        metric=UsageMetric.USERS,
        quantity=3,
    )

    await create_usage_record(
        db_session,
        organization_id=organization["id"],
        subscription=subscription,
        metric=UsageMetric.STORAGE,
        quantity=512,
    )

    response = await client.get(
        (
            f"/api/v1/organizations/{organization['id']}"
            "/usage/history?offset=0&limit=1"
        ),
        headers={
            "Authorization": f"Bearer {access_token}",
        },
    )

    assert response.status_code == 200
    assert len(response.json()) == 1


@pytest.mark.asyncio
async def test_get_usage_history_invalid_pagination(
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
            "/usage/history?offset=-1"
        ),
        headers={
            "Authorization": f"Bearer {access_token}",
        },
    )

    assert response.status_code == 422


@pytest.mark.asyncio
async def test_get_usage_history_limit_exceeded(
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
            "/usage/history?limit=101"
        ),
        headers={
            "Authorization": f"Bearer {access_token}",
        },
    )

    assert response.status_code == 422


@pytest.mark.asyncio
async def test_get_usage_history_invalid_metric(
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
            "/usage/history?metric=invalid_metric"
        ),
        headers={
            "Authorization": f"Bearer {access_token}",
        },
    )

    assert response.status_code == 422


@pytest.mark.asyncio
async def test_get_usage_history_without_token(
    client: AsyncClient,
) -> None:
    response = await client.get(
        f"/api/v1/organizations/{uuid4()}/usage/history",
    )

    assert response.status_code == 401


@pytest.mark.asyncio
async def test_get_usage_history_as_non_member(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    _, owner_token = await register_and_login(
        client,
        prefix="usage_history_owner",
    )

    organization = await create_organization(
        client,
        owner_token,
    )

    plan = await create_plan(db_session)

    subscription_response = await client.post(
        f"/api/v1/organizations/{organization['id']}/subscriptions",
        headers={
            "Authorization": f"Bearer {owner_token}",
        },
        json={
            "plan_id": str(plan.id),
        },
    )

    assert subscription_response.status_code == 201

    _, outsider_token = await register_and_login(
        client,
        prefix="usage_history_outsider",
    )

    response = await client.get(
        f"/api/v1/organizations/{organization['id']}/usage/history",
        headers={
            "Authorization": f"Bearer {outsider_token}",
        },
    )

    assert response.status_code == 403
