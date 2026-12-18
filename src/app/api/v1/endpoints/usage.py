from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.constants import MAX_PAGE_SIZE, UsageMetric
from app.core.dependencies import get_current_user
from app.database.session import get_db
from app.models.user import User
from app.schemas.usage import (
    OrganizationUsageResponse,
    UsageRecordResponse,
)
from app.services.usage import UsageService

router = APIRouter()


@router.get(
    "/organizations/{organization_id}/usage",
    response_model=OrganizationUsageResponse,
    status_code=status.HTTP_200_OK,
    summary="Get organization usage summary",
)
async def get_usage_summary(
    organization_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> OrganizationUsageResponse:
    usage_service = UsageService(db)

    return await usage_service.get_usage_summary(
        current_user=current_user,
        organization_id=organization_id,
    )


@router.get(
    "/organizations/{organization_id}/usage/history",
    response_model=list[UsageRecordResponse],
    status_code=status.HTTP_200_OK,
    summary="Get organization usage history",
)
async def get_usage_history(
    organization_id: UUID,
    metric: UsageMetric | None = Query(default=None),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=20, ge=1, le=MAX_PAGE_SIZE),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[UsageRecordResponse]:
    usage_service = UsageService(db)

    return await usage_service.get_usage_history(
        current_user=current_user,
        organization_id=organization_id,
        metric=metric,
        offset=offset,
        limit=limit,
    )
