from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator


class PermissionCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=2, max_length=150)
    resource: str = Field(min_length=2, max_length=100)
    action: str = Field(min_length=2, max_length=50)
    description: str | None = Field(default=None, max_length=255)

    @field_validator("name", "resource", "action")
    @classmethod
    def normalize_string(cls, value: str) -> str:
        normalized = value.strip().lower()

        if len(normalized) < 2:
            raise ValueError("Value must contain at least 2 characters")

        return normalized


class PermissionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    resource: str
    action: str
    description: str | None
    is_system_permission: bool
    created_at: datetime
