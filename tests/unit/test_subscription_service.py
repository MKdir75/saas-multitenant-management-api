from datetime import UTC, datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import pytest
from sqlalchemy.exc import IntegrityError

from app.core.exceptions import (
    PermissionDeniedException,
    ResourceConflictException,
    ResourceNotFoundException,
    TenantIsolationException,
)
from app.schemas.subscription import SubscriptionCreate, SubscriptionUpdate
from app.services.subscription import SubscriptionService


@pytest.fixture
def mock_db():
    return AsyncMock()


@pytest.fixture
def current_user():
    return SimpleNamespace(
        id=uuid4(),
        full_name="Test User",
        email="test@example.com",
    )


@pytest.fixture
def organization():
    return SimpleNamespace(
        id=uuid4(),
        is_active=True,
    )


@pytest.fixture
def admin_membership():
    return SimpleNamespace(
        is_active=True,
        role=SimpleNamespace(name="ORGANIZATION_ADMIN"),
    )


@pytest.fixture
def member_membership():
    return SimpleNamespace(
        is_active=True,
        role=SimpleNamespace(name="MEMBER"),
    )


@pytest.fixture
def plan():
    return SimpleNamespace(
        id=uuid4(),
        name="Professional",
        code="professional",
        price=Decimal("29.99"),
        is_active=True,
    )


@pytest.fixture
def subscription(organization, plan):
    now = datetime.now(UTC)

    return SimpleNamespace(
        id=uuid4(),
        organization_id=organization.id,
        plan_id=plan.id,
        status="trialing",
        current_period_start=now,
        current_period_end=now + timedelta(days=7),
        trial_ends_at=now + timedelta(days=7),
        cancel_at_period_end=False,
    )


@pytest.fixture
def subscription_data(plan):
    return SubscriptionCreate(plan_id=plan.id)


@pytest.fixture
def mock_repositories(organization, admin_membership):
    organization_repository = AsyncMock()
    organization_repository.get_by_id.return_value = organization
    organization_repository.get_by_id_for_update.return_value = organization

    membership_repository = AsyncMock()
    membership_repository.get_active_membership_with_role.return_value = (
        admin_membership
    )

    plan_repository = AsyncMock()

    subscription_repository = AsyncMock()
    subscription_repository.get_current_subscription.return_value = None

    with (
        patch(
            "app.services.subscription.OrganizationRepository",
            return_value=organization_repository,
        ),
        patch(
            "app.services.subscription.MembershipRepository",
            return_value=membership_repository,
        ),
        patch(
            "app.services.subscription.PlanRepository",
            return_value=plan_repository,
        ),
        patch(
            "app.services.subscription.SubscriptionRepository",
            return_value=subscription_repository,
        ),
    ):
        yield SimpleNamespace(
            organization=organization_repository,
            membership=membership_repository,
            plan=plan_repository,
            subscription=subscription_repository,
        )


@pytest.mark.asyncio
async def test_create_subscription_success(
    mock_db,
    current_user,
    organization,
    plan,
    subscription,
    subscription_data,
    mock_repositories,
):
    repositories = mock_repositories

    repositories.plan.get_by_id.return_value = plan
    repositories.subscription.create.return_value = subscription

    service = SubscriptionService(mock_db)

    result = await service.create_subscription(
        current_user,
        organization.id,
        subscription_data,
    )

    assert result is subscription

    repositories.organization.get_by_id_for_update.assert_awaited_once_with(
        organization.id,
    )

    repositories.membership.get_active_membership_with_role.assert_awaited_once_with(
        user_id=current_user.id,
        organization_id=organization.id,
    )

    repositories.plan.get_by_id.assert_awaited_once_with(plan.id)

    repositories.subscription.create.assert_awaited_once()

    created_data = repositories.subscription.create.await_args.args[0]

    assert created_data["organization_id"] == organization.id
    assert created_data["plan_id"] == plan.id
    assert created_data["status"] == "trialing"
    assert created_data["cancel_at_period_end"] is False
    assert created_data["current_period_start"].tzinfo is not None
    assert (
        created_data["current_period_end"]
        - created_data["current_period_start"]
        == timedelta(days=7)
    )

    mock_db.commit.assert_awaited_once()
    mock_db.rollback.assert_not_awaited()


@pytest.mark.asyncio
async def test_create_subscription_organization_not_found(
    mock_db,
    current_user,
    organization,
    subscription_data,
    mock_repositories,
):
    mock_repositories.organization.get_by_id_for_update.return_value = None

    service = SubscriptionService(mock_db)

    with pytest.raises(ResourceNotFoundException):
        await service.create_subscription(
            current_user,
            organization.id,
            subscription_data,
        )

    mock_repositories.subscription.create.assert_not_awaited()
    mock_db.commit.assert_not_awaited()
    mock_db.rollback.assert_awaited_once()


@pytest.mark.asyncio
async def test_create_subscription_inactive_organization(
    mock_db,
    current_user,
    organization,
    subscription_data,
    mock_repositories,
):
    organization.is_active = False

    service = SubscriptionService(mock_db)

    with pytest.raises(PermissionDeniedException):
        await service.create_subscription(
            current_user,
            organization.id,
            subscription_data,
        )

    mock_repositories.subscription.create.assert_not_awaited()
    mock_db.rollback.assert_awaited_once()


@pytest.mark.asyncio
async def test_create_subscription_duplicate(
    mock_db,
    current_user,
    organization,
    subscription,
    subscription_data,
    mock_repositories,
):
    mock_repositories.subscription.get_current_subscription.return_value = (
        subscription
    )

    service = SubscriptionService(mock_db)

    with pytest.raises(ResourceConflictException):
        await service.create_subscription(
            current_user,
            organization.id,
            subscription_data,
        )

    mock_repositories.plan.get_by_id.assert_not_awaited()
    mock_repositories.subscription.create.assert_not_awaited()
    mock_db.rollback.assert_awaited_once()


@pytest.mark.asyncio
async def test_create_subscription_without_active_membership(
    mock_db,
    current_user,
    organization,
    subscription_data,
    mock_repositories,
):
    mock_repositories.membership.get_active_membership_with_role.return_value = (
        None
    )

    service = SubscriptionService(mock_db)

    with pytest.raises(TenantIsolationException):
        await service.create_subscription(
            current_user,
            organization.id,
            subscription_data,
        )

    mock_repositories.subscription.create.assert_not_awaited()
    mock_db.rollback.assert_awaited_once()


@pytest.mark.asyncio
async def test_create_subscription_as_non_admin(
    mock_db,
    current_user,
    organization,
    member_membership,
    subscription_data,
    mock_repositories,
):
    mock_repositories.membership.get_active_membership_with_role.return_value = (
        member_membership
    )

    service = SubscriptionService(mock_db)

    with pytest.raises(PermissionDeniedException):
        await service.create_subscription(
            current_user,
            organization.id,
            subscription_data,
        )

    mock_repositories.subscription.create.assert_not_awaited()
    mock_db.rollback.assert_awaited_once()


@pytest.mark.asyncio
async def test_create_subscription_plan_not_found(
    mock_db,
    current_user,
    organization,
    subscription_data,
    mock_repositories,
):
    mock_repositories.subscription.get_current_subscription.return_value = None
    mock_repositories.plan.get_by_id.return_value = None

    service = SubscriptionService(mock_db)

    with pytest.raises(ResourceNotFoundException):
        await service.create_subscription(
            current_user,
            organization.id,
            subscription_data,
        )

    mock_repositories.subscription.create.assert_not_awaited()
    mock_db.rollback.assert_awaited_once()


@pytest.mark.asyncio
async def test_create_subscription_inactive_plan(
    mock_db,
    current_user,
    organization,
    plan,
    subscription_data,
    mock_repositories,
):
    plan.is_active = False

    mock_repositories.subscription.get_current_subscription.return_value = None
    mock_repositories.plan.get_by_id.return_value = plan

    service = SubscriptionService(mock_db)

    with pytest.raises(PermissionDeniedException):
        await service.create_subscription(
            current_user,
            organization.id,
            subscription_data,
        )

    mock_repositories.subscription.create.assert_not_awaited()
    mock_db.rollback.assert_awaited_once()


@pytest.mark.asyncio
async def test_create_subscription_integrity_error(
    mock_db,
    current_user,
    organization,
    plan,
    subscription_data,
    mock_repositories,
):
    mock_repositories.plan.get_by_id.return_value = plan

    mock_repositories.subscription.create.side_effect = IntegrityError(
        "INSERT",
        {},
        Exception("Unique constraint violation"),
    )

    service = SubscriptionService(mock_db)

    with pytest.raises(ResourceConflictException):
        await service.create_subscription(
            current_user,
            organization.id,
            subscription_data,
        )

    mock_db.rollback.assert_awaited_once()
    mock_db.commit.assert_not_awaited()


@pytest.mark.asyncio
async def test_get_current_subscription_success(
    mock_db,
    current_user,
    organization,
    subscription,
    mock_repositories,
):
    mock_repositories.subscription.get_current_subscription.return_value = (
        subscription
    )

    service = SubscriptionService(mock_db)

    result = await service.get_current_subscription(
        current_user,
        organization.id,
    )

    assert result is subscription

    mock_repositories.subscription.get_current_subscription.assert_awaited_once_with(
        organization.id,
    )


@pytest.mark.asyncio
async def test_get_current_subscription_not_found(
    mock_db,
    current_user,
    organization,
    mock_repositories,
):
    mock_repositories.subscription.get_current_subscription.return_value = None

    service = SubscriptionService(mock_db)

    result = await service.get_current_subscription(
        current_user,
        organization.id,
    )

    assert result is None


@pytest.mark.asyncio
async def test_get_organization_subscriptions_success(
    mock_db,
    current_user,
    organization,
    subscription,
    mock_repositories,
):
    mock_repositories.subscription.get_organization_subscriptions.return_value = [
        subscription
    ]

    service = SubscriptionService(mock_db)

    result = await service.get_organization_subscriptions(
        current_user,
        organization.id,
        offset=0,
        limit=20,
    )

    assert result == [subscription]

    mock_repositories.subscription.get_organization_subscriptions.assert_awaited_once_with(
        organization_id=organization.id,
        offset=0,
        limit=20,
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("offset", "limit"),
    [
        (-1, 20),
        (0, 0),
        (0, 101),
    ],
)
async def test_get_organization_subscriptions_invalid_pagination(
    mock_db,
    current_user,
    organization,
    mock_repositories,
    offset,
    limit,
):
    service = SubscriptionService(mock_db)

    with pytest.raises(ValueError):
        await service.get_organization_subscriptions(
            current_user,
            organization.id,
            offset=offset,
            limit=limit,
        )

    mock_repositories.subscription.get_organization_subscriptions.assert_not_awaited()


@pytest.mark.asyncio
async def test_update_subscription_success(
    mock_db,
    current_user,
    organization,
    subscription,
    mock_repositories,
):
    update_data = SubscriptionUpdate(cancel_at_period_end=True)

    mock_repositories.subscription.get_by_id.return_value = subscription
    mock_repositories.subscription.update.return_value = subscription

    service = SubscriptionService(mock_db)

    result = await service.update_subscription(
        current_user,
        organization.id,
        subscription.id,
        update_data,
    )

    assert result is subscription

    mock_repositories.organization.get_by_id_for_update.assert_awaited_once_with(
        organization.id,
    )

    mock_repositories.subscription.get_by_id.assert_awaited_once_with(
        subscription.id,
    )

    mock_repositories.subscription.update.assert_awaited_once_with(
        subscription,
        {"cancel_at_period_end": True},
    )

    mock_db.commit.assert_awaited_once()
    mock_db.rollback.assert_not_awaited()


@pytest.mark.asyncio
async def test_update_subscription_not_found(
    mock_db,
    current_user,
    organization,
    mock_repositories,
):
    mock_repositories.subscription.get_by_id.return_value = None

    service = SubscriptionService(mock_db)

    with pytest.raises(ResourceNotFoundException):
        await service.update_subscription(
            current_user,
            organization.id,
            uuid4(),
            SubscriptionUpdate(cancel_at_period_end=True),
        )

    mock_repositories.subscription.update.assert_not_awaited()
    mock_db.rollback.assert_awaited_once()


@pytest.mark.asyncio
async def test_update_subscription_from_another_organization(
    mock_db,
    current_user,
    organization,
    subscription,
    mock_repositories,
):
    subscription.organization_id = uuid4()
    mock_repositories.subscription.get_by_id.return_value = subscription

    service = SubscriptionService(mock_db)

    with pytest.raises(TenantIsolationException):
        await service.update_subscription(
            current_user,
            organization.id,
            subscription.id,
            SubscriptionUpdate(cancel_at_period_end=True),
        )

    mock_repositories.subscription.update.assert_not_awaited()
    mock_db.rollback.assert_awaited_once()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "status",
    ["cancelled", "expired"],
)
async def test_update_non_current_subscription(
    mock_db,
    current_user,
    organization,
    subscription,
    mock_repositories,
    status,
):
    subscription.status = status
    mock_repositories.subscription.get_by_id.return_value = subscription

    service = SubscriptionService(mock_db)

    with pytest.raises(ResourceConflictException):
        await service.update_subscription(
            current_user,
            organization.id,
            subscription.id,
            SubscriptionUpdate(cancel_at_period_end=True),
        )

    mock_repositories.subscription.update.assert_not_awaited()
    mock_db.rollback.assert_awaited_once()


@pytest.mark.asyncio
async def test_update_subscription_integrity_error(
    mock_db,
    current_user,
    organization,
    subscription,
    mock_repositories,
):
    mock_repositories.subscription.get_by_id.return_value = subscription

    mock_repositories.subscription.update.side_effect = IntegrityError(
        "UPDATE",
        {},
        Exception("Database constraint violation"),
    )

    service = SubscriptionService(mock_db)

    with pytest.raises(ResourceConflictException):
        await service.update_subscription(
            current_user,
            organization.id,
            subscription.id,
            SubscriptionUpdate(cancel_at_period_end=True),
        )

    mock_db.rollback.assert_awaited_once()
    mock_db.commit.assert_not_awaited()


@pytest.mark.asyncio
async def test_update_subscription_commit_error(
    mock_db,
    current_user,
    organization,
    subscription,
    mock_repositories,
):
    mock_repositories.subscription.get_by_id.return_value = subscription
    mock_repositories.subscription.update.return_value = subscription

    mock_db.commit.side_effect = RuntimeError("Commit failed")

    service = SubscriptionService(mock_db)

    with pytest.raises(RuntimeError, match="Commit failed"):
        await service.update_subscription(
            current_user,
            organization.id,
            subscription.id,
            SubscriptionUpdate(cancel_at_period_end=True),
        )

    mock_db.commit.assert_awaited_once()
    mock_db.rollback.assert_awaited_once()
