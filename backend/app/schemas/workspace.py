import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict

from app.models.enums import SubscriptionStatus, WorkspaceRole


class PlanResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    key: str
    name: str
    price_cents: int
    stripe_price_id: str | None
    database_limit: int
    analysis_limit: int
    ai_optimization_limit: int
    history_retention_days: int
    team_member_limit: int
    private_agent_available: bool
    features: dict


class SubscriptionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    status: SubscriptionStatus
    trial_started_at: datetime | None
    trial_ends_at: datetime | None
    current_period_end: datetime | None
    plan: PlanResponse


class WorkspaceResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    slug: str
    role: WorkspaceRole
    subscription: SubscriptionResponse | None = None


class WorkspaceMemberResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    user_id: uuid.UUID
    email: str
    full_name: str | None
    role: WorkspaceRole


class InviteMemberRequest(BaseModel):
    email: str
    role: WorkspaceRole


class UpdateMemberRoleRequest(BaseModel):
    role: WorkspaceRole
