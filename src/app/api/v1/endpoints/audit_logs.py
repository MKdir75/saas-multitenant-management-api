from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.constants import MAX_PAGE_SIZE
from app.core.dependencies import get_current_user
from app.database.session import get_db
from app.models.user import User
from app.schemas.audit_log import AuditLogResponse
from app.services.audit_log import AuditLogService

router = APIRouter()


@router.get(
    "/organizations/{organization_id}/audit-logs",
    response_model=list[AuditLogResponse],
    status_code=status.HTTP_200_OK,
    summary="Get organization audit logs",
)
async def get_organization_audit_logs(
    organization_id: UUID,
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=20, ge=1, le=MAX_PAGE_SIZE),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[AuditLogResponse]:
    audit_log_service = AuditLogService(db)

    return await audit_log_service.get_organization_logs(
        current_user=current_user,
        organization_id=organization_id,
        offset=offset,
        limit=limit,
    )
