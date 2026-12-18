from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import pytest
from sqlalchemy.exc import IntegrityError

from app.core.constants import UsageMetric
from app.core.exceptions import (
    PermissionDeniedException,
    ResourceConflictException,
    ResourceNotFoundException,
    SubscriptionLimitException,
    TenantIsolationException,
)
from app.services.usage import UsageService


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
        max_users=10,
        max_storage_mb=2048,
        max_api_requests=20000,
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
    )


@pytest.fixture
def usage_record(organization, subscription):
    return SimpleNamespace(
        id=uuid4(),
        organization_id=organization.id,
        metric=UsageMetric.USERS.value,
        quantity=5,
        period_start=subscription.current_period_start,
        period_end=subscription.current_period_end,
        recorded_at=datetime.now(UTC),
    )


@pytest.fixture
def mock_repositories(organization, admin_membership):
    organization_repository = AsyncMock()
    organization_repository.get_by_id.return_value = organization
    organization_repository.get_by_id_for_update.return_value = organization

    membership_repository = AsyncMock()
    membership_repository.get_active_membership_with_role.return_value = (
        admin_membership
    )

    subscription_repository = AsyncMock()
    subscription_repository.get_current_subscription.return_value = None

    plan_repository = AsyncMock()

    usage_repository = AsyncMock()
    usage_repository.get_usage_record.return_value = None
    usage_repository.get_organization_usage.return_value = []
    usage_repository.get_usage_by_metric.return_value = []

    with (
        patch(
            "app.services.usage.OrganizationRepository",
            return_value=organization_repository,
        ),
        patch(
            "app.services.usage.MembershipRepository",
            return_value=membership_repository,
        ),
        patch(
            "app.services.usage.SubscriptionRepository",
            return_value=subscription_repository,
        ),
        patch(
            "app.services.usage.PlanRepository",
            return_value=plan_repository,
        ),
        patch(
            "app.services.usage.UsageRecordRepository",
            return_value=usage_repository,
        ),
    ):
        yield SimpleNamespace(
            organization=organization_repository,
            membership=membership_repository,
            subscription=subscription_repository,
            plan=plan_repository,
            usage=usage_repository,
        )


def make_updated_record(record, quantity):
    return SimpleNamespace(
        **{
            **vars(record),
            "quantity": quantity,
        }
    )


@pytest.mark.asyncio
async def test_validate_pagination_success(mock_db):
    service = UsageService(mock_db)

    service._validate_pagination(offset=0, limit=20)


@pytest.mark.parametrize(
    ("offset", "limit"),
    [
        (-1, 20),
        (0, 0),
        (0, 101),
    ],
)
@pytest.mark.asyncio
async def test_validate_pagination_invalid(mock_db, offset, limit):
    service = UsageService(mock_db)

    with pytest.raises(ValueError):
        service._validate_pagination(offset=offset, limit=limit)


@pytest.mark.asyncio
async def test_require_organization_admin_organization_not_found(
    mock_db,
    current_user,
    mock_repositories,
):
    mock_repositories.organization.get_by_id.return_value = None

    service = UsageService(mock_db)

    with pytest.raises(ResourceNotFoundException):
        await service._require_organization_admin(
            current_user.id,
            uuid4(),
        )


@pytest.mark.asyncio
async def test_require_organization_admin_inactive_organization(
    mock_db,
    current_user,
    organization,
    mock_repositories,
):
    organization.is_active = False

    service = UsageService(mock_db)

    with pytest.raises(PermissionDeniedException):
        await service._require_organization_admin(
            current_user.id,
            organization.id,
        )


@pytest.mark.asyncio
async def test_require_organization_admin_without_membership(
    mock_db,
    current_user,
    organization,
    mock_repositories,
):
    mock_repositories.membership.get_active_membership_with_role.return_value = (
        None
    )

    service = UsageService(mock_db)

    with pytest.raises(TenantIsolationException):
        await service._require_organization_admin(
            current_user.id,
            organization.id,
        )


@pytest.mark.asyncio
async def test_require_organization_admin_as_member(
    mock_db,
    current_user,
    organization,
    member_membership,
    mock_repositories,
):
    mock_repositories.membership.get_active_membership_with_role.return_value = (
        member_membership
    )

    service = UsageService(mock_db)

    with pytest.raises(PermissionDeniedException):
        await service._require_organization_admin(
            current_user.id,
            organization.id,
        )


@pytest.mark.asyncio
async def test_require_organization_admin_success(
    mock_db,
    current_user,
    organization,
    mock_repositories,
):
    service = UsageService(mock_db)

    result = await service._require_organization_admin(
        current_user.id,
        organization.id,
    )

    assert result is None

    mock_repositories.organization.get_by_id.assert_awaited_once_with(
        organization.id
    )
    mock_repositories.membership.get_active_membership_with_role.assert_awaited_once_with(
        user_id=current_user.id,
        organization_id=organization.id,
    )


@pytest.mark.asyncio
async def test_get_usage_summary_success(
    mock_db,
    current_user,
    organization,
    subscription,
    plan,
    mock_repositories,
):
    mock_repositories.subscription.get_current_subscription.return_value = (
        subscription
    )
    mock_repositories.plan.get_by_id.return_value = plan

    service = UsageService(mock_db)

    result = await service.get_usage_summary(
        current_user,
        organization.id,
    )

    assert result.organization_id == organization.id
    assert result.subscription_id == subscription.id
    assert result.plan_name == plan.name
    assert len(result.metrics) == 3

    for metric in result.metrics:
        assert metric.current_usage == 0
        assert metric.remaining >= 0


@pytest.mark.asyncio
async def test_get_usage_summary_with_existing_records(
    mock_db,
    current_user,
    organization,
    subscription,
    plan,
    usage_record,
    mock_repositories,
):
    mock_repositories.subscription.get_current_subscription.return_value = (
        subscription
    )
    mock_repositories.plan.get_by_id.return_value = plan
    mock_repositories.usage.get_usage_record.side_effect = [
        usage_record,
        None,
        None,
    ]

    service = UsageService(mock_db)

    result = await service.get_usage_summary(
        current_user,
        organization.id,
    )

    users_metric = next(
        item for item in result.metrics
        if item.metric == UsageMetric.USERS
    )

    assert users_metric.current_usage == 5
    assert users_metric.limit == 10
    assert users_metric.remaining == 5
    assert users_metric.usage_percentage == 50.0


@pytest.mark.asyncio
async def test_get_usage_summary_without_subscription(
    mock_db,
    current_user,
    organization,
    mock_repositories,
):
    mock_repositories.subscription.get_current_subscription.return_value = None

    service = UsageService(mock_db)

    with pytest.raises(ResourceNotFoundException):
        await service.get_usage_summary(
            current_user,
            organization.id,
        )


@pytest.mark.asyncio
async def test_get_usage_summary_plan_not_found(
    mock_db,
    current_user,
    organization,
    subscription,
    mock_repositories,
):
    mock_repositories.subscription.get_current_subscription.return_value = (
        subscription
    )
    mock_repositories.plan.get_by_id.return_value = None

    service = UsageService(mock_db)

    with pytest.raises(ResourceNotFoundException):
        await service.get_usage_summary(
            current_user,
            organization.id,
        )


@pytest.mark.asyncio
async def test_get_usage_history_success(
    mock_db,
    current_user,
    organization,
    usage_record,
    mock_repositories,
):
    mock_repositories.usage.get_organization_usage.return_value = [
        usage_record
    ]

    service = UsageService(mock_db)

    result = await service.get_usage_history(
        current_user,
        organization.id,
        offset=0,
        limit=20,
    )

    assert len(result) == 1
    assert result[0].id == usage_record.id
    assert result[0].recorded_at == usage_record.recorded_at

    mock_repositories.usage.get_organization_usage.assert_awaited_once_with(
        organization_id=organization.id,
        offset=0,
        limit=20,
    )


@pytest.mark.asyncio
async def test_get_usage_history_filtered_by_metric(
    mock_db,
    current_user,
    organization,
    usage_record,
    mock_repositories,
):
    mock_repositories.usage.get_usage_by_metric.return_value = [
        usage_record
    ]

    service = UsageService(mock_db)

    result = await service.get_usage_history(
        current_user,
        organization.id,
        metric=UsageMetric.USERS,
    )

    assert len(result) == 1
    assert result[0].metric == UsageMetric.USERS

    mock_repositories.usage.get_usage_by_metric.assert_awaited_once_with(
        organization_id=organization.id,
        metric=UsageMetric.USERS.value,
        offset=0,
        limit=20,
    )


@pytest.mark.asyncio
async def test_get_usage_history_invalid_pagination(
    mock_db,
    current_user,
    organization,
    mock_repositories,
):
    service = UsageService(mock_db)

    with pytest.raises(ValueError):
        await service.get_usage_history(
            current_user,
            organization.id,
            offset=-1,
        )

    mock_repositories.usage.get_organization_usage.assert_not_awaited()


@pytest.mark.asyncio
async def test_adjust_usage_invalid_metric(mock_db):
    service = UsageService(mock_db)

    with pytest.raises(TypeError):
        await service.adjust_usage(
            organization_id=uuid4(),
            metric="users",
            delta=1,
        )


@pytest.mark.parametrize(
    "delta",
    [True, False, 1.5, "5", None],
)
@pytest.mark.asyncio
async def test_adjust_usage_invalid_delta(mock_db, delta):
    service = UsageService(mock_db)

    with pytest.raises(TypeError):
        await service.adjust_usage(
            organization_id=uuid4(),
            metric=UsageMetric.USERS,
            delta=delta,
        )


@pytest.mark.asyncio
async def test_adjust_usage_zero_delta(mock_db):
    service = UsageService(mock_db)

    with pytest.raises(ValueError):
        await service.adjust_usage(
            organization_id=uuid4(),
            metric=UsageMetric.USERS,
            delta=0,
        )


@pytest.mark.asyncio
async def test_adjust_usage_create_record_success(
    mock_db,
    organization,
    subscription,
    plan,
    mock_repositories,
):
    mock_repositories.subscription.get_current_subscription.return_value = (
        subscription
    )
    mock_repositories.plan.get_by_id.return_value = plan

    service = UsageService(mock_db)

    await service.adjust_usage(
        organization.id,
        UsageMetric.USERS,
        1,
    )

    mock_repositories.usage.create.assert_awaited_once_with(
        {
            "organization_id": organization.id,
            "metric": UsageMetric.USERS.value,
            "quantity": 1,
            "period_start": subscription.current_period_start,
            "period_end": subscription.current_period_end,
        }
    )
    mock_db.commit.assert_awaited_once()


@pytest.mark.asyncio
async def test_adjust_usage_increment_existing_record(
    mock_db,
    organization,
    subscription,
    plan,
    usage_record,
    mock_repositories,
):
    mock_repositories.subscription.get_current_subscription.return_value = (
        subscription
    )
    mock_repositories.plan.get_by_id.return_value = plan

    updated_record = make_updated_record(usage_record, 7)
    mock_repositories.usage.get_usage_record.return_value = usage_record
    mock_repositories.usage.update.return_value = updated_record

    service = UsageService(mock_db)

    result = await service.adjust_usage(
        organization.id,
        UsageMetric.USERS,
        2,
    )

    assert result.quantity == 7

    mock_repositories.usage.update.assert_awaited_once_with(
        usage_record,
        {"quantity": 7},
    )
    mock_db.commit.assert_awaited_once()


@pytest.mark.asyncio
async def test_adjust_usage_decrement_existing_record(
    mock_db,
    organization,
    subscription,
    plan,
    usage_record,
    mock_repositories,
):
    mock_repositories.subscription.get_current_subscription.return_value = (
        subscription
    )
    mock_repositories.plan.get_by_id.return_value = plan

    updated_record = make_updated_record(usage_record, 3)
    mock_repositories.usage.get_usage_record.return_value = usage_record
    mock_repositories.usage.update.return_value = updated_record

    service = UsageService(mock_db)

    result = await service.adjust_usage(
        organization.id,
        UsageMetric.USERS,
        -2,
    )

    assert result.quantity == 3

    mock_repositories.usage.update.assert_awaited_once_with(
        usage_record,
        {"quantity": 3},
    )
    mock_db.commit.assert_awaited_once()


@pytest.mark.asyncio
async def test_adjust_usage_cannot_be_negative(
    mock_db,
    organization,
    subscription,
    plan,
    usage_record,
    mock_repositories,
):
    mock_repositories.subscription.get_current_subscription.return_value = (
        subscription
    )
    mock_repositories.plan.get_by_id.return_value = plan
    mock_repositories.usage.get_usage_record.return_value = usage_record

    service = UsageService(mock_db)

    with pytest.raises(ValueError):
        await service.adjust_usage(
            organization.id,
            UsageMetric.USERS,
            -10,
        )

    mock_db.rollback.assert_awaited_once()
    mock_repositories.usage.update.assert_not_awaited()


@pytest.mark.asyncio
async def test_adjust_usage_limit_exceeded(
    mock_db,
    organization,
    subscription,
    plan,
    usage_record,
    mock_repositories,
):
    usage_record.quantity = 10

    mock_repositories.subscription.get_current_subscription.return_value = (
        subscription
    )
    mock_repositories.plan.get_by_id.return_value = plan
    mock_repositories.usage.get_usage_record.return_value = usage_record

    service = UsageService(mock_db)

    with pytest.raises(SubscriptionLimitException):
        await service.adjust_usage(
            organization.id,
            UsageMetric.USERS,
            1,
        )

    mock_db.rollback.assert_awaited_once()
    mock_repositories.usage.update.assert_not_awaited()


@pytest.mark.asyncio
async def test_adjust_usage_exactly_at_limit(
    mock_db,
    organization,
    subscription,
    plan,
    usage_record,
    mock_repositories,
):
    usage_record.quantity = 9

    mock_repositories.subscription.get_current_subscription.return_value = (
        subscription
    )
    mock_repositories.plan.get_by_id.return_value = plan

    updated_record = make_updated_record(usage_record, 10)
    mock_repositories.usage.get_usage_record.return_value = usage_record
    mock_repositories.usage.update.return_value = updated_record

    service = UsageService(mock_db)

    result = await service.adjust_usage(
        organization.id,
        UsageMetric.USERS,
        1,
    )

    assert result.quantity == 10

    mock_repositories.usage.update.assert_awaited_once_with(
        usage_record,
        {"quantity": 10},
    )
    mock_db.commit.assert_awaited_once()


@pytest.mark.asyncio
async def test_adjust_usage_organization_not_found(
    mock_db,
    organization,
    mock_repositories,
):
    mock_repositories.organization.get_by_id_for_update.return_value = None

    service = UsageService(mock_db)

    with pytest.raises(ResourceNotFoundException):
        await service.adjust_usage(
            organization.id,
            UsageMetric.USERS,
            1,
        )

    mock_db.rollback.assert_awaited_once()


@pytest.mark.asyncio
async def test_adjust_usage_inactive_organization(
    mock_db,
    organization,
    mock_repositories,
):
    organization.is_active = False

    service = UsageService(mock_db)

    with pytest.raises(PermissionDeniedException):
        await service.adjust_usage(
            organization.id,
            UsageMetric.USERS,
            1,
        )

    mock_db.rollback.assert_awaited_once()


@pytest.mark.asyncio
async def test_adjust_usage_without_subscription(
    mock_db,
    organization,
    mock_repositories,
):
    mock_repositories.subscription.get_current_subscription.return_value = None

    service = UsageService(mock_db)

    with pytest.raises(ResourceNotFoundException):
        await service.adjust_usage(
            organization.id,
            UsageMetric.USERS,
            1,
        )

    mock_db.rollback.assert_awaited_once()


@pytest.mark.asyncio
async def test_adjust_usage_plan_not_found(
    mock_db,
    organization,
    subscription,
    mock_repositories,
):
    mock_repositories.subscription.get_current_subscription.return_value = (
        subscription
    )
    mock_repositories.plan.get_by_id.return_value = None

    service = UsageService(mock_db)

    with pytest.raises(ResourceNotFoundException):
        await service.adjust_usage(
            organization.id,
            UsageMetric.USERS,
            1,
        )

    mock_db.rollback.assert_awaited_once()


@pytest.mark.asyncio
async def test_adjust_usage_integrity_error(
    mock_db,
    organization,
    subscription,
    plan,
    mock_repositories,
):
    mock_repositories.subscription.get_current_subscription.return_value = (
        subscription
    )
    mock_repositories.plan.get_by_id.return_value = plan
    mock_repositories.usage.create.side_effect = IntegrityError(
        "statement",
        {},
        Exception("duplicate"),
    )

    service = UsageService(mock_db)

    with pytest.raises(ResourceConflictException):
        await service.adjust_usage(
            organization.id,
            UsageMetric.USERS,
            1,
        )

    mock_db.rollback.assert_awaited_once()


@pytest.mark.asyncio
async def test_adjust_usage_commit_error(
    mock_db,
    organization,
    subscription,
    plan,
    mock_repositories,
):
    mock_repositories.subscription.get_current_subscription.return_value = (
        subscription
    )
    mock_repositories.plan.get_by_id.return_value = plan
    mock_db.commit.side_effect = RuntimeError("Database commit failed")

    service = UsageService(mock_db)

    with pytest.raises(RuntimeError):
        await service.adjust_usage(
            organization.id,
            UsageMetric.USERS,
            1,
        )

    mock_db.rollback.assert_awaited_once()
