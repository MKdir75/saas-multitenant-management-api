from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.permission import PermissionResponse


class RolePermissionAssign(BaseModel):
    model_config = ConfigDict(extra="forbid")

    permission_id: UUID = Field(
        description="ID of the permission to assign to the role"
    )


class RolePermissionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    role_id: UUID
    permission_id: UUID


class RolePermissionsResponse(BaseModel):
    role_id: UUID
    permissions: list[PermissionResponse]
