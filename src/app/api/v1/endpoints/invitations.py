from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.dependencies import get_current_user
from app.database.session import get_db
from app.models.invitation import Invitation
from app.models.user import User
from app.schemas.invitation import (
    InvitationAccept,
    InvitationAcceptedResponse,
    InvitationCreate,
    InvitationCreateResponse,
    InvitationResponse,
)
from app.services.invitation import InvitationService

router = APIRouter()


@router.post(
    "/organizations/{organization_id}/invitations",
    response_model=InvitationCreateResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create an organization invitation",
)
async def create_invitation(
    organization_id: UUID,
    invitation_data: InvitationCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> InvitationCreateResponse:
    invitation_service = InvitationService(db)

    invitation, raw_token = await invitation_service.create_invitation(
        current_user=current_user,
        organization_id=organization_id,
        invitation_data=invitation_data,
    )

    return InvitationCreateResponse(
        invitation=InvitationResponse.model_validate(invitation),
        invitation_token=raw_token,
    )


@router.get(
    "/organizations/{organization_id}/invitations",
    response_model=list[InvitationResponse],
    status_code=status.HTTP_200_OK,
    summary="Get organization invitations",
)
async def get_organization_invitations(
    organization_id: UUID,
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=20, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[Invitation]:
    invitation_service = InvitationService(db)

    return await invitation_service.get_organization_invitations(
        current_user=current_user,
        organization_id=organization_id,
        offset=offset,
        limit=limit,
    )


@router.delete(
    "/organizations/{organization_id}/invitations/{invitation_id}",
    response_model=InvitationResponse,
    status_code=status.HTTP_200_OK,
    summary="Revoke an organization invitation",
)
async def revoke_invitation(
    organization_id: UUID,
    invitation_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Invitation:
    invitation_service = InvitationService(db)

    return await invitation_service.revoke_invitation(
        current_user=current_user,
        organization_id=organization_id,
        invitation_id=invitation_id,
    )


@router.post(
    "/invitations/accept",
    response_model=InvitationAcceptedResponse,
    status_code=status.HTTP_200_OK,
    summary="Accept an invitation",
)
async def accept_invitation(
    invitation_data: InvitationAccept,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> InvitationAcceptedResponse:
    invitation_service = InvitationService(db)

    membership = await invitation_service.accept_invitation(
        current_user=current_user,
        raw_token=invitation_data.token,
    )

    return InvitationAcceptedResponse(
        message="Invitation accepted successfully",
        membership=membership,
    )
