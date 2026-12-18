from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.core.constants import UsageMetric


class UsageRecordResponse(BaseModel):
    id: UUID
    organization_id: UUID
    metric: UsageMetric
    quantity: int = Field(ge=0)
    period_start: datetime
    period_end: datetime
    recorded_at: datetime

    model_config = ConfigDict(from_attributes=True)


class UsageSummaryItem(BaseModel):
    metric: UsageMetric
    current_usage: int = Field(ge=0)
    limit: int = Field(ge=0)
    remaining: int = Field(ge=0)
    usage_percentage: float = Field(ge=0)


class OrganizationUsageResponse(BaseModel):
    organization_id: UUID
    subscription_id: UUID
    plan_name: str
    period_start: datetime
    period_end: datetime
    metrics: list[UsageSummaryItem]
