from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.dependencies import get_current_user
from app.database.session import get_db
from app.models.permission import Permission
from app.models.user import User
from app.schemas.permission import (
    PermissionCreate,
    PermissionResponse,
)
from app.services.permission import PermissionService

router = APIRouter()


@router.post(
    "/",
    response_model=PermissionResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a permission",
)
async def create_permission(
    permission_data: PermissionCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Permission:
    permission_service = PermissionService(db)

    return await permission_service.create_permission(
        current_user=current_user,
        permission_data=permission_data,
    )


@router.get(
    "/",
    response_model=list[PermissionResponse],
    status_code=status.HTTP_200_OK,
    summary="Get all permissions",
)
async def get_all_permissions(
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=20, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[Permission]:
    permission_service = PermissionService(db)

    return await permission_service.get_all_permissions(
        current_user=current_user,
        offset=offset,
        limit=limit,
    )
