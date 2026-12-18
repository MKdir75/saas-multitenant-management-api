from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.dependencies import get_current_user
from app.database.session import get_db
from app.models.membership import Membership
from app.models.user import User
from app.schemas.membership import (
    MembershipResponse,
    MembershipRoleUpdate,
)
from app.services.membership import MembershipService

router = APIRouter()


@router.get(
    "/me",
    response_model=list[MembershipResponse],
    status_code=status.HTTP_200_OK,
    summary="Get current user's memberships",
)
async def get_my_memberships(
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=20, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[Membership]:
    membership_service = MembershipService(db)

    return await membership_service.get_my_memberships(
        current_user=current_user,
        offset=offset,
        limit=limit,
    )


@router.get(
    "/organizations/{organization_id}/members",
    response_model=list[MembershipResponse],
    status_code=status.HTTP_200_OK,
    summary="Get organization members",
)
async def get_organization_members(
    organization_id: UUID,
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=20, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[Membership]:
    membership_service = MembershipService(db)

    return await membership_service.get_organization_members(
        current_user=current_user,
        organization_id=organization_id,
        offset=offset,
        limit=limit,
    )


@router.patch(
    "/organizations/{organization_id}/members/{membership_id}/role",
    response_model=MembershipResponse,
    status_code=status.HTTP_200_OK,
    summary="Update organization member role",
)
async def update_member_role(
    organization_id: UUID,
    membership_id: UUID,
    role_data: MembershipRoleUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Membership:
    membership_service = MembershipService(db)

    return await membership_service.update_member_role(
        current_user=current_user,
        organization_id=organization_id,
        membership_id=membership_id,
        new_role_id=role_data.role_id,
    )


@router.delete(
    "/organizations/{organization_id}/members/{membership_id}",
    response_model=MembershipResponse,
    status_code=status.HTTP_200_OK,
    summary="Deactivate organization member",
)
async def deactivate_member(
    organization_id: UUID,
    membership_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Membership:
    membership_service = MembershipService(db)

    return await membership_service.deactivate_member(
        current_user=current_user,
        organization_id=organization_id,
        membership_id=membership_id,
    )
