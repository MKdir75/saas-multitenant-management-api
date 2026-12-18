from uuid import UUID

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.constants import (
    DEFAULT_PAGE_SIZE,
    MAX_PAGE_SIZE,
    UsageMetric,
)
from app.core.exceptions import (
    PermissionDeniedException,
    ResourceConflictException,
    ResourceNotFoundException,
    SubscriptionLimitException,
    TenantIsolationException,
)
from app.models.usage_record import UsageRecord
from app.models.user import User
from app.repositories.membership import MembershipRepository
from app.repositories.organization import OrganizationRepository
from app.repositories.plan import PlanRepository
from app.repositories.subscription import SubscriptionRepository
from app.repositories.usage_record import UsageRecordRepository
from app.schemas.usage import (
    OrganizationUsageResponse,
    UsageRecordResponse,
    UsageSummaryItem,
)


class UsageService:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db
        self.usage_repository = UsageRecordRepository(db)
        self.organization_repository = OrganizationRepository(db)
        self.subscription_repository = SubscriptionRepository(db)
        self.plan_repository = PlanRepository(db)
        self.membership_repository = MembershipRepository(db)

    @staticmethod
    def _validate_pagination(
        offset: int,
        limit: int,
    ) -> None:
        if offset < 0:
            raise ValueError("Offset cannot be negative")

        if limit < 1 or limit > MAX_PAGE_SIZE:
            raise ValueError(
                f"Limit must be between 1 and {MAX_PAGE_SIZE}"
            )

    async def _require_organization_admin(
        self,
        user_id: UUID,
        organization_id: UUID,
    ) -> None:
        organization = await self.organization_repository.get_by_id(
            organization_id
        )

        if organization is None:
            raise ResourceNotFoundException(
                "Organization not found"
            )

        if not organization.is_active:
            raise PermissionDeniedException(
                "Organization is inactive"
            )

        membership = (
            await self.membership_repository.get_active_membership_with_role(
                user_id=user_id,
                organization_id=organization_id,
            )
        )

        if membership is None:
            raise TenantIsolationException(
                "You are not an active member of this organization"
            )

        if membership.role.name != "ORGANIZATION_ADMIN":
            raise PermissionDeniedException(
                "Organization admin permission required"
            )

    async def _get_subscription_and_plan(
        self,
        organization_id: UUID,
    ):
        subscription = (
            await self.subscription_repository.get_current_subscription(
                organization_id
            )
        )

        if subscription is None:
            raise ResourceNotFoundException(
                "Current subscription not found"
            )

        plan = await self.plan_repository.get_by_id(
            subscription.plan_id
        )

        if plan is None:
            raise ResourceNotFoundException(
                "Subscription plan not found"
            )

        return subscription, plan

    @staticmethod
    def _get_metric_limit(
        plan,
        metric: UsageMetric,
    ) -> int:
        limits = {
            UsageMetric.USERS: plan.max_users,
            UsageMetric.STORAGE: plan.max_storage_mb,
            UsageMetric.API_REQUESTS: plan.max_api_requests,
        }

        return limits[metric]

    async def get_usage_summary(
        self,
        current_user: User,
        organization_id: UUID,
    ) -> OrganizationUsageResponse:
        await self._require_organization_admin(
            user_id=current_user.id,
            organization_id=organization_id,
        )

        subscription, plan = (
            await self._get_subscription_and_plan(
                organization_id
            )
        )

        metrics = []

        for metric in UsageMetric:
            record = await self.usage_repository.get_usage_record(
                organization_id=organization_id,
                metric=metric.value,
                period_start=subscription.current_period_start,
                period_end=subscription.current_period_end,
            )

            current_usage = record.quantity if record else 0
            limit = self._get_metric_limit(plan, metric)

            metrics.append(
                UsageSummaryItem(
                    metric=metric,
                    current_usage=current_usage,
                    limit=limit,
                    remaining=max(limit - current_usage, 0),
                    usage_percentage=(
                        current_usage / limit * 100
                        if limit > 0
                        else 0.0
                    ),
                )
            )

        return OrganizationUsageResponse(
            organization_id=organization_id,
            subscription_id=subscription.id,
            plan_name=plan.name,
            period_start=subscription.current_period_start,
            period_end=subscription.current_period_end,
            metrics=metrics,
        )

    async def get_usage_history(
        self,
        current_user: User,
        organization_id: UUID,
        metric: UsageMetric | None = None,
        offset: int = 0,
        limit: int = DEFAULT_PAGE_SIZE,
    ) -> list[UsageRecordResponse]:
        self._validate_pagination(offset, limit)

        await self._require_organization_admin(
            user_id=current_user.id,
            organization_id=organization_id,
        )

        if metric is not None:
            records = await self.usage_repository.get_usage_by_metric(
                organization_id=organization_id,
                metric=metric.value,
                offset=offset,
                limit=limit,
            )
        else:
            records = await self.usage_repository.get_organization_usage(
                organization_id=organization_id,
                offset=offset,
                limit=limit,
            )

        return [
            UsageRecordResponse.model_validate(record)
            for record in records
        ]

    async def adjust_usage(
        self,
        organization_id: UUID,
        metric: UsageMetric,
        delta: int,
    ) -> UsageRecord:
        if not isinstance(metric, UsageMetric):
            raise TypeError("Invalid usage metric")

        if isinstance(delta, bool) or not isinstance(delta, int):
            raise TypeError("Usage adjustment must be an integer")

        if delta == 0:
            raise ValueError("Usage adjustment cannot be zero")

        try:
            # Serialize usage changes for this organization.
            organization = (
                await self.organization_repository.get_by_id_for_update(
                    organization_id
                )
            )

            if organization is None:
                raise ResourceNotFoundException(
                    "Organization not found"
                )

            if not organization.is_active:
                raise PermissionDeniedException(
                    "Organization is inactive"
                )

            subscription, plan = (
                await self._get_subscription_and_plan(
                    organization_id
                )
            )

            record = await self.usage_repository.get_usage_record(
                organization_id=organization_id,
                metric=metric.value,
                period_start=subscription.current_period_start,
                period_end=subscription.current_period_end,
            )

            current_usage = record.quantity if record else 0
            new_quantity = current_usage + delta

            if new_quantity < 0:
                raise ValueError(
                    "Usage cannot be less than zero"
                )

            limit = self._get_metric_limit(plan, metric)

            if new_quantity > limit:
                raise SubscriptionLimitException(
                    f"{metric.value} limit exceeded. "
                    f"Current usage: {current_usage}, "
                    f"requested usage: {new_quantity}, "
                    f"plan limit: {limit}"
                )

            if record is None:
                record = await self.usage_repository.create(
                    {
                        "organization_id": organization_id,
                        "metric": metric.value,
                        "quantity": new_quantity,
                        "period_start": subscription.current_period_start,
                        "period_end": subscription.current_period_end,
                    }
                )
            else:
                record = await self.usage_repository.update(
                    record,
                    {"quantity": new_quantity},
                )

            await self.db.commit()
            return record

        except IntegrityError as exc:
            await self.db.rollback()
            raise ResourceConflictException(
                "Usage could not be updated because of a conflict"
            ) from exc

        except Exception:
            await self.db.rollback()
            raise
