from datetime import datetime
from decimal import Decimal
from uuid import uuid4

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.membership import Membership
from app.models.plan import Plan
from app.models.subscription import Subscription
from app.models.user import User


async def register_and_login(
    client: AsyncClient,
    prefix: str = "subscription_user",
) -> tuple[dict, str]:
    email = f"{prefix}_{uuid4().hex[:10]}@example.com"
    password = "StrongPassword123!"

    register_response = await client.post(
        "/api/v1/auth/register",
        json={
            "full_name": "Subscription Test User",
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
            "name": "Subscription Test Organization",
            "slug": f"subscription-org-{uuid4().hex[:10]}",
        },
    )

    assert response.status_code == 201

    return response.json()


async def create_plan(
    db_session: AsyncSession,
    *,
    is_active: bool = True,
) -> Plan:
    plan = Plan(
        name=f"Test Plan {uuid4().hex[:8]}",
        code=f"test-{uuid4().hex[:10]}",
        description="Subscription integration test plan",
        price=Decimal("29.99"),
        currency="USD",
        billing_interval="monthly",
        max_users=10,
        max_storage_mb=2048,
        max_api_requests=20000,
        is_active=is_active,
    )

    db_session.add(plan)
    await db_session.flush()
    await db_session.refresh(plan)

    return plan


@pytest.mark.asyncio
async def test_create_subscription_success(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    _, access_token = await register_and_login(client)
    organization = await create_organization(client, access_token)
    plan = await create_plan(db_session)

    response = await client.post(
        f"/api/v1/organizations/{organization['id']}/subscriptions",
        headers={
            "Authorization": f"Bearer {access_token}",
        },
        json={
            "plan_id": str(plan.id),
        },
    )

    assert response.status_code == 201

    data = response.json()

    assert data["id"] is not None
    assert data["organization_id"] == organization["id"]
    assert data["plan_id"] == str(plan.id)
    assert data["status"] == "trialing"
    assert data["cancel_at_period_end"] is False

    start = datetime.fromisoformat(
        data["current_period_start"]
    )
    end = datetime.fromisoformat(
        data["current_period_end"]
    )
    trial_end = datetime.fromisoformat(
        data["trial_ends_at"]
    )

    assert start.tzinfo is not None
    assert end.tzinfo is not None
    assert trial_end.tzinfo is not None

    assert (end - start).total_seconds() == 7 * 24 * 60 * 60
    assert trial_end == end

    result = await db_session.execute(
        select(Subscription).where(
            Subscription.id == data["id"],
        )
    )

    subscription = result.scalar_one()

    assert subscription.status == "trialing"
    assert subscription.plan_id == plan.id


@pytest.mark.asyncio
async def test_create_subscription_without_token(
    client: AsyncClient,
) -> None:
    response = await client.post(
        f"/api/v1/organizations/{uuid4()}/subscriptions",
        json={
            "plan_id": str(uuid4()),
        },
    )

    assert response.status_code == 401


@pytest.mark.asyncio
async def test_create_subscription_with_invalid_plan(
    client: AsyncClient,
) -> None:
    _, access_token = await register_and_login(client)
    organization = await create_organization(client, access_token)

    response = await client.post(
        f"/api/v1/organizations/{organization['id']}/subscriptions",
        headers={
            "Authorization": f"Bearer {access_token}",
        },
        json={
            "plan_id": str(uuid4()),
        },
    )

    assert response.status_code == 404


@pytest.mark.asyncio
async def test_create_subscription_with_inactive_plan(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    _, access_token = await register_and_login(client)
    organization = await create_organization(client, access_token)
    plan = await create_plan(db_session, is_active=False)

    response = await client.post(
        f"/api/v1/organizations/{organization['id']}/subscriptions",
        headers={
            "Authorization": f"Bearer {access_token}",
        },
        json={
            "plan_id": str(plan.id),
        },
    )

    assert response.status_code == 403


@pytest.mark.asyncio
async def test_create_duplicate_current_subscription(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    _, access_token = await register_and_login(client)
    organization = await create_organization(client, access_token)
    plan = await create_plan(db_session)

    url = (
        f"/api/v1/organizations/{organization['id']}/subscriptions"
    )
    headers = {
        "Authorization": f"Bearer {access_token}",
    }
    payload = {
        "plan_id": str(plan.id),
    }

    first_response = await client.post(
        url,
        headers=headers,
        json=payload,
    )

    second_response = await client.post(
        url,
        headers=headers,
        json=payload,
    )

    assert first_response.status_code == 201
    assert second_response.status_code == 409


@pytest.mark.asyncio
async def test_create_subscription_as_non_admin(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    _, admin_token = await register_and_login(
        client,
        prefix="subscription_admin",
    )
    organization = await create_organization(
        client,
        admin_token,
    )

    _, member_token = await register_and_login(
        client,
        prefix="subscription_member",
    )

    member_register_response = await client.post(
        "/api/v1/organizations/",
        headers={
            "Authorization": f"Bearer {member_token}",
        },
        json={
            "name": "Member Organization",
            "slug": f"member-org-{uuid4().hex[:10]}",
        },
    )

    assert member_register_response.status_code == 201

    member_result = await db_session.execute(
        select(User).where(
            User.email.like("subscription_member_%@example.com"),
        )
    )
    member = member_result.scalar_one()

    admin_org_id = organization["id"]

    membership_result = await db_session.execute(
        select(Membership).where(
            Membership.user_id == member.id,
            Membership.organization_id == admin_org_id,
        )
    )

    assert membership_result.scalar_one_or_none() is None

    plan = await create_plan(db_session)

    response = await client.post(
        f"/api/v1/organizations/{admin_org_id}/subscriptions",
        headers={
            "Authorization": f"Bearer {member_token}",
        },
        json={
            "plan_id": str(plan.id),
        },
    )

    assert response.status_code == 403


@pytest.mark.asyncio
async def test_get_current_subscription(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    _, access_token = await register_and_login(client)
    organization = await create_organization(client, access_token)
    plan = await create_plan(db_session)

    create_response = await client.post(
        f"/api/v1/organizations/{organization['id']}/subscriptions",
        headers={
            "Authorization": f"Bearer {access_token}",
        },
        json={
            "plan_id": str(plan.id),
        },
    )

    assert create_response.status_code == 201

    response = await client.get(
        f"/api/v1/organizations/{organization['id']}/subscriptions/current",
        headers={
            "Authorization": f"Bearer {access_token}",
        },
    )

    assert response.status_code == 200
    assert response.json()["status"] == "trialing"


@pytest.mark.asyncio
async def test_get_current_subscription_not_found(
    client: AsyncClient,
) -> None:
    _, access_token = await register_and_login(client)
    organization = await create_organization(client, access_token)

    response = await client.get(
        f"/api/v1/organizations/{organization['id']}/subscriptions/current",
        headers={
            "Authorization": f"Bearer {access_token}",
        },
    )

    assert response.status_code == 404


@pytest.mark.asyncio
async def test_list_organization_subscriptions(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    _, access_token = await register_and_login(client)
    organization = await create_organization(client, access_token)
    plan = await create_plan(db_session)

    create_response = await client.post(
        f"/api/v1/organizations/{organization['id']}/subscriptions",
        headers={
            "Authorization": f"Bearer {access_token}",
        },
        json={
            "plan_id": str(plan.id),
        },
    )

    assert create_response.status_code == 201

    response = await client.get(
        f"/api/v1/organizations/{organization['id']}/subscriptions",
        headers={
            "Authorization": f"Bearer {access_token}",
        },
    )

    assert response.status_code == 200
    assert len(response.json()) == 1
    assert response.json()[0]["status"] == "trialing"


@pytest.mark.asyncio
async def test_list_subscriptions_invalid_pagination(
    client: AsyncClient,
) -> None:
    _, access_token = await register_and_login(client)
    organization = await create_organization(client, access_token)

    response = await client.get(
        f"/api/v1/organizations/{organization['id']}/subscriptions?offset=-1",
        headers={
            "Authorization": f"Bearer {access_token}",
        },
    )

    assert response.status_code == 422


@pytest.mark.asyncio
async def test_schedule_subscription_cancellation(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    _, access_token = await register_and_login(client)
    organization = await create_organization(client, access_token)
    plan = await create_plan(db_session)

    create_response = await client.post(
        f"/api/v1/organizations/{organization['id']}/subscriptions",
        headers={
            "Authorization": f"Bearer {access_token}",
        },
        json={
            "plan_id": str(plan.id),
        },
    )

    assert create_response.status_code == 201

    subscription_id = create_response.json()["id"]

    response = await client.patch(
        (
            f"/api/v1/organizations/{organization['id']}"
            f"/subscriptions/{subscription_id}"
        ),
        headers={
            "Authorization": f"Bearer {access_token}",
        },
        json={
            "cancel_at_period_end": True,
        },
    )

    assert response.status_code == 200
    assert response.json()["cancel_at_period_end"] is True


@pytest.mark.asyncio
async def test_reverse_subscription_cancellation(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    _, access_token = await register_and_login(client)
    organization = await create_organization(client, access_token)
    plan = await create_plan(db_session)

    create_response = await client.post(
        f"/api/v1/organizations/{organization['id']}/subscriptions",
        headers={
            "Authorization": f"Bearer {access_token}",
        },
        json={
            "plan_id": str(plan.id),
        },
    )

    assert create_response.status_code == 201

    subscription_id = create_response.json()["id"]

    response = await client.patch(
        (
            f"/api/v1/organizations/{organization['id']}"
            f"/subscriptions/{subscription_id}"
        ),
        headers={
            "Authorization": f"Bearer {access_token}",
        },
        json={
            "cancel_at_period_end": False,
        },
    )

    assert response.status_code == 200
    assert response.json()["cancel_at_period_end"] is False


@pytest.mark.asyncio
async def test_update_subscription_from_another_organization(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    _, first_token = await register_and_login(
        client,
        prefix="subscription_first",
    )
    first_org = await create_organization(client, first_token)

    _, second_token = await register_and_login(
        client,
        prefix="subscription_second",
    )
    second_org = await create_organization(client, second_token)

    plan = await create_plan(db_session)

    create_response = await client.post(
        f"/api/v1/organizations/{first_org['id']}/subscriptions",
        headers={
            "Authorization": f"Bearer {first_token}",
        },
        json={
            "plan_id": str(plan.id),
        },
    )

    assert create_response.status_code == 201

    subscription_id = create_response.json()["id"]

    response = await client.patch(
        (
            f"/api/v1/organizations/{second_org['id']}"
            f"/subscriptions/{subscription_id}"
        ),
        headers={
            "Authorization": f"Bearer {second_token}",
        },
        json={
            "cancel_at_period_end": True,
        },
    )

    assert response.status_code == 403


@pytest.mark.asyncio
async def test_update_subscription_not_found(
    client: AsyncClient,
) -> None:
    _, access_token = await register_and_login(client)
    organization = await create_organization(client, access_token)

    response = await client.patch(
        (
            f"/api/v1/organizations/{organization['id']}"
            f"/subscriptions/{uuid4()}"
        ),
        headers={
            "Authorization": f"Bearer {access_token}",
        },
        json={
            "cancel_at_period_end": True,
        },
    )

    assert response.status_code == 404


@pytest.mark.asyncio
async def test_create_subscription_for_another_organization(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    _, first_token = await register_and_login(
        client,
        prefix="subscription_owner",
    )
    first_org = await create_organization(client, first_token)

    _, second_token = await register_and_login(
        client,
        prefix="subscription_outsider",
    )

    plan = await create_plan(db_session)

    response = await client.post(
        f"/api/v1/organizations/{first_org['id']}/subscriptions",
        headers={
            "Authorization": f"Bearer {second_token}",
        },
        json={
            "plan_id": str(plan.id),
        },
    )

    assert response.status_code == 403


@pytest.mark.asyncio
async def test_create_subscription_invalid_payload(
    client: AsyncClient,
) -> None:
    _, access_token = await register_and_login(client)
    organization = await create_organization(client, access_token)

    response = await client.post(
        f"/api/v1/organizations/{organization['id']}/subscriptions",
        headers={
            "Authorization": f"Bearer {access_token}",
        },
        json={
            "plan_id": str(uuid4()),
            "unexpected_field": "invalid",
        },
    )

    assert response.status_code == 422
