import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel


class AdminUserResponse(BaseModel):
    id: uuid.UUID
    email: str
    full_name: str | None
    email_verified: bool
    is_active: bool
    is_superadmin: bool
    last_login_at: datetime | None
    created_at: datetime
    workspace_count: int


class PaginatedResponse(BaseModel):
    total: int
    limit: int
    offset: int


class AdminUsersResponse(PaginatedResponse):
    items: list[AdminUserResponse]


class AdminWorkspaceResponse(BaseModel):
    id: uuid.UUID
    name: str
    slug: str
    member_count: int
    plan_key: str | None
    plan_name: str | None
    subscription_status: str | None
    created_at: datetime


class AdminWorkspacesResponse(PaginatedResponse):
    items: list[AdminWorkspaceResponse]


class SubscriptionOverviewResponse(BaseModel):
    mrr_cents: int
    by_plan: dict[str, Any]


class AIUsageByModel(BaseModel):
    model: str
    recommendation_count: int
    input_tokens: int
    output_tokens: int
    estimated_cost_usd: float


class AIUsageOverviewResponse(BaseModel):
    since: str
    by_model: list[AIUsageByModel]


class AdminConnectionResponse(BaseModel):
    id: uuid.UUID
    name: str
    host: str
    connection_mode: str
    last_test_status: str
    workspace_id: uuid.UUID
    workspace_name: str
    created_at: datetime


class AdminConnectionsResponse(PaginatedResponse):
    items: list[AdminConnectionResponse]


class AdminAgentResponse(BaseModel):
    id: uuid.UUID
    workspace_id: uuid.UUID
    workspace_name: str
    connection_id: uuid.UUID
    connection_name: str
    status: str
    agent_version: str | None
    last_seen_at: datetime | None


class FailedIntegrationsResponse(BaseModel):
    failed_connections: list[AdminConnectionResponse]
    disconnected_agents: list[AdminAgentResponse]


class AdminAlertResponse(BaseModel):
    id: uuid.UUID
    workspace_id: uuid.UUID
    workspace_name: str
    alert_type: str
    severity: str
    title: str
    message: str
    is_read: bool
    created_at: datetime


class AdminAlertsResponse(PaginatedResponse):
    items: list[AdminAlertResponse]


class ErrorLogResponse(BaseModel):
    id: uuid.UUID
    path: str
    method: str
    status_code: int
    error_message: str
    created_at: datetime


class ErrorLogsResponse(PaginatedResponse):
    items: list[ErrorLogResponse]


class AuditLogResponse(BaseModel):
    id: uuid.UUID
    actor_email: str | None
    workspace_name: str | None
    action: str
    target_type: str | None
    target_id: str | None
    context: dict
    ip_address: str | None
    created_at: datetime


class AuditLogsResponse(PaginatedResponse):
    items: list[AuditLogResponse]


class SystemHealthResponse(BaseModel):
    total_users: int
    active_users: int
    total_workspaces: int
    active_subscriptions: int
    trialing_subscriptions: int
    total_database_connections: int
    failed_database_connections: int
    total_agents: int
    unread_alerts: int
    errors_last_24h: int
