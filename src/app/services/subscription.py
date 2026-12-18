from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.constants import DEFAULT_PAGE_SIZE, MAX_PAGE_SIZE
from app.core.exceptions import (
    PermissionDeniedException,
    ResourceConflictException,
    ResourceNotFoundException,
    TenantIsolationException,
)
from app.models.subscription import Subscription
from app.models.user import User
from app.repositories.membership import MembershipRepository
from app.repositories.organization import OrganizationRepository
from app.repositories.plan import PlanRepository
from app.repositories.subscription import SubscriptionRepository
from app.schemas.subscription import SubscriptionCreate, SubscriptionUpdate

TRIAL_DURATION_DAYS = 7


class SubscriptionService:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db
        self.subscription_repository = SubscriptionRepository(db)
        self.organization_repository = OrganizationRepository(db)
        self.membership_repository = MembershipRepository(db)
        self.plan_repository = PlanRepository(db)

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
            raise ResourceNotFoundException("Organization not found")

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

    async def create_subscription(
        self,
        current_user: User,
        organization_id: UUID,
        subscription_data: SubscriptionCreate,
    ) -> Subscription:
        try:
            # Serialize subscription creation for this organization.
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

            await self._require_organization_admin(
                user_id=current_user.id,
                organization_id=organization_id,
            )

            existing_subscription = (
                await self.subscription_repository.get_current_subscription(
                    organization_id
                )
            )

            if existing_subscription is not None:
                raise ResourceConflictException(
                    "Organization already has a current subscription"
                )

            plan = await self.plan_repository.get_by_id(
                subscription_data.plan_id
            )

            if plan is None:
                raise ResourceNotFoundException("Plan not found")

            if not plan.is_active:
                raise PermissionDeniedException(
                    "Selected plan is inactive"
                )

            now = datetime.now(UTC)
            trial_end = now + timedelta(days=TRIAL_DURATION_DAYS)

            subscription = await self.subscription_repository.create(
                {
                    "organization_id": organization_id,
                    "plan_id": plan.id,
                    "status": "trialing",
                    "current_period_start": now,
                    "current_period_end": trial_end,
                    "trial_ends_at": trial_end,
                    "cancel_at_period_end": False,
                    "canceled_at": None,
                }
            )

            await self.db.commit()
            return subscription

        except IntegrityError as exc:
            await self.db.rollback()
            raise ResourceConflictException(
                "Subscription could not be created because of a conflict"
            ) from exc

        except Exception:
            await self.db.rollback()
            raise

    async def get_current_subscription(
        self,
        current_user: User,
        organization_id: UUID,
    ) -> Subscription | None:
        await self._require_organization_admin(
            user_id=current_user.id,
            organization_id=organization_id,
        )

        return await self.subscription_repository.get_current_subscription(
            organization_id
        )

    async def get_organization_subscriptions(
        self,
        current_user: User,
        organization_id: UUID,
        offset: int = 0,
        limit: int = DEFAULT_PAGE_SIZE,
    ) -> list[Subscription]:
        self._validate_pagination(offset, limit)

        await self._require_organization_admin(
            user_id=current_user.id,
            organization_id=organization_id,
        )

        return (
            await self.subscription_repository.get_organization_subscriptions(
                organization_id=organization_id,
                offset=offset,
                limit=limit,
            )
        )

    async def update_subscription(
        self,
        current_user: User,
        organization_id: UUID,
        subscription_id: UUID,
        subscription_data: SubscriptionUpdate,
    ) -> Subscription:
        try:
            # Serialize subscription mutations for this organization.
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

            await self._require_organization_admin(
                user_id=current_user.id,
                organization_id=organization_id,
            )

            subscription = await self.subscription_repository.get_by_id(
                subscription_id
            )

            if subscription is None:
                raise ResourceNotFoundException(
                    "Subscription not found"
                )

            if subscription.organization_id != organization_id:
                raise TenantIsolationException(
                    "Subscription does not belong to this organization"
                )

            if subscription.status not in (
                "trialing",
                "active",
                "past_due",
            ):
                raise ResourceConflictException(
                    "Only current subscriptions can be updated"
                )

            update_data = subscription_data.model_dump(
                exclude_unset=True
            )

            updated_subscription = (
                await self.subscription_repository.update(
                    subscription,
                    update_data,
                )
            )

            await self.db.commit()
            return updated_subscription

        except IntegrityError as exc:
            await self.db.rollback()
            raise ResourceConflictException(
                "Subscription could not be updated because of a conflict"
            ) from exc

        except Exception:
            await self.db.rollback()
            raise
