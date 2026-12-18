from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class MembershipResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    user_id: UUID
    organization_id: UUID
    role_id: UUID
    is_active: bool
    joined_at: datetime
    created_at: datetime


class MembershipRoleUpdate(BaseModel):
    role_id: UUID = Field(
        description="ID of the new role assigned to the member"
    )


class OrganizationMemberResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    user_id: UUID
    organization_id: UUID
    role_id: UUID
    is_active: bool
    joined_at: datetime
    created_at: datetime
