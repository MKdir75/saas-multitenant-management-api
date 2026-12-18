from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.membership import MembershipResponse


class InvitationCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: str = Field(
        min_length=5,
        max_length=255,
        description="Email address of the person being invited",
    )
    role_id: UUID = Field(
        description="Organization-specific role assigned to the invitee",
    )


class InvitationAccept(BaseModel):
    model_config = ConfigDict(extra="forbid")

    token: str = Field(
        min_length=32,
        max_length=512,
        description="Raw invitation token",
    )


class InvitationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    organization_id: UUID
    invited_by_id: UUID
    role_id: UUID | None
    email: str
    status: str
    expires_at: datetime
    accepted_at: datetime | None
    created_at: datetime


class InvitationCreateResponse(BaseModel):
    invitation: InvitationResponse
    invitation_token: str = Field(
        description=(
            "Raw invitation token. Returned temporarily for "
            "development until email delivery is implemented."
        ),
    )


class InvitationAcceptedResponse(BaseModel):
    message: str
    membership: MembershipResponse
