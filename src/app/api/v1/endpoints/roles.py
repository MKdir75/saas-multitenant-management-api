from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.dependencies import get_current_user
from app.database.session import get_db
from app.models.role import Role
from app.models.user import User
from app.schemas.role import (
    RoleCreate,
    RoleResponse,
    RoleUpdate,
)
from app.schemas.role_permission import (
    RolePermissionAssign,
    RolePermissionResponse,
    RolePermissionsResponse,
)
from app.services.role import RoleService
from app.services.role_permission import RolePermissionService

router = APIRouter()


@router.post(
    "/organizations/{organization_id}/roles",
    response_model=RoleResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create an organization role",
)
async def create_role(
    organization_id: UUID,
    role_data: RoleCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Role:
    role_service = RoleService(db)

    return await role_service.create_role(
        current_user=current_user,
        organization_id=organization_id,
        role_data=role_data,
    )


@router.get(
    "/organizations/{organization_id}/roles",
    response_model=list[RoleResponse],
    status_code=status.HTTP_200_OK,
    summary="Get organization roles",
)
async def get_organization_roles(
    organization_id: UUID,
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=20, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[Role]:
    role_service = RoleService(db)

    return await role_service.get_organization_roles(
        current_user=current_user,
        organization_id=organization_id,
        offset=offset,
        limit=limit,
    )


@router.patch(
    "/organizations/{organization_id}/roles/{role_id}",
    response_model=RoleResponse,
    status_code=status.HTTP_200_OK,
    summary="Update an organization role",
)
async def update_role(
    organization_id: UUID,
    role_id: UUID,
    role_data: RoleUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Role:
    role_service = RoleService(db)

    return await role_service.update_role(
        current_user=current_user,
        organization_id=organization_id,
        role_id=role_id,
        role_data=role_data,
    )


@router.post(
    "/organizations/{organization_id}/roles/{role_id}/permissions",
    response_model=RolePermissionResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Assign a permission to a role",
)
async def assign_permission_to_role(
    organization_id: UUID,
    role_id: UUID,
    permission_data: RolePermissionAssign,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> RolePermissionResponse:
    service = RolePermissionService(db)

    return await service.assign_permission(
        current_user=current_user,
        organization_id=organization_id,
        role_id=role_id,
        permission_id=permission_data.permission_id,
    )


@router.get(
    "/organizations/{organization_id}/roles/{role_id}/permissions",
    response_model=RolePermissionsResponse,
    status_code=status.HTTP_200_OK,
    summary="Get permissions assigned to a role",
)
async def get_role_permissions(
    organization_id: UUID,
    role_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> RolePermissionsResponse:
    service = RolePermissionService(db)

    return await service.get_role_permissions(
        current_user=current_user,
        organization_id=organization_id,
        role_id=role_id,
    )


@router.delete(
    "/organizations/{organization_id}/roles/{role_id}/permissions/{permission_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Remove a permission from a role",
)
async def remove_permission_from_role(
    organization_id: UUID,
    role_id: UUID,
    permission_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> None:
    service = RolePermissionService(db)

    await service.remove_permission(
        current_user=current_user,
        organization_id=organization_id,
        role_id=role_id,
        permission_id=permission_id,
    )
