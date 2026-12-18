from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.constants import MAX_PAGE_SIZE
from app.core.dependencies import get_current_user
from app.core.exceptions import ResourceNotFoundException
from app.database.session import get_db
from app.models.user import User
from app.schemas.subscription import (
    SubscriptionCreate,
    SubscriptionResponse,
    SubscriptionUpdate,
)
from app.services.subscription import SubscriptionService

router = APIRouter()


@router.post(
    "/organizations/{organization_id}/subscriptions",
    response_model=SubscriptionResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create organization subscription",
)
async def create_subscription(
    organization_id: UUID,
    subscription_data: SubscriptionCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    subscription_service = SubscriptionService(db)

    return await subscription_service.create_subscription(
        current_user,
        organization_id,
        subscription_data,
    )


@router.get(
    "/organizations/{organization_id}/subscriptions/current",
    response_model=SubscriptionResponse,
    status_code=status.HTTP_200_OK,
    summary="Get current organization subscription",
)
async def get_current_subscription(
    organization_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    subscription_service = SubscriptionService(db)

    subscription = await subscription_service.get_current_subscription(
        current_user,
        organization_id,
    )

    if subscription is None:
        raise ResourceNotFoundException("Current subscription not found")

    return subscription


@router.get(
    "/organizations/{organization_id}/subscriptions",
    response_model=list[SubscriptionResponse],
    status_code=status.HTTP_200_OK,
    summary="List organization subscriptions",
)
async def get_organization_subscriptions(
    organization_id: UUID,
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=20, ge=1, le=MAX_PAGE_SIZE),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    subscription_service = SubscriptionService(db)

    return await subscription_service.get_organization_subscriptions(
        current_user,
        organization_id,
        offset,
        limit,
    )


@router.patch(
    "/organizations/{organization_id}/subscriptions/{subscription_id}",
    response_model=SubscriptionResponse,
    status_code=status.HTTP_200_OK,
    summary="Update organization subscription",
)
async def update_subscription(
    organization_id: UUID,
    subscription_id: UUID,
    subscription_data: SubscriptionUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    subscription_service = SubscriptionService(db)

    return await subscription_service.update_subscription(
        current_user,
        organization_id,
        subscription_id,
        subscription_data,
    )
