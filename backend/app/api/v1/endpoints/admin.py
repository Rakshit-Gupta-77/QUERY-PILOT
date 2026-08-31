import uuid

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import require_platform_admin
from app.services.agent_service import status_for
from app.core.database import get_db
from app.models.user import User
from app.schemas.admin import (
    AdminAgentResponse,
    AdminAlertResponse,
    AdminAlertsResponse,
    AdminConnectionResponse,
    AdminConnectionsResponse,
    AdminUserResponse,
    AdminUsersResponse,
    AdminWorkspaceResponse,
    AdminWorkspacesResponse,
    AIUsageOverviewResponse,
    AuditLogResponse,
    AuditLogsResponse,
    ErrorLogResponse,
    ErrorLogsResponse,
    FailedIntegrationsResponse,
    SubscriptionOverviewResponse,
    SystemHealthResponse,
)
from app.services.admin_service import AdminService

router = APIRouter(prefix="/admin", tags=["admin"])

DEFAULT_LIMIT = 50


def _connection_response(connection) -> AdminConnectionResponse:
    return AdminConnectionResponse(
        id=connection.id,
        name=connection.name,
        host=connection.host,
        connection_mode=connection.connection_mode,
        last_test_status=connection.last_test_status.value,
        workspace_id=connection.workspace_id,
        workspace_name=connection.workspace.name,
        created_at=connection.created_at,
    )


def _agent_response(agent) -> AdminAgentResponse:
    return AdminAgentResponse(
        id=agent.id,
        workspace_id=agent.workspace_id,
        workspace_name=agent.workspace.name,
        connection_id=agent.connection_id,
        connection_name=agent.connection.name,
        status=status_for(agent),
        agent_version=agent.agent_version,
        last_seen_at=agent.last_seen_at,
    )


@router.get("/users", response_model=AdminUsersResponse)
async def list_users(
    limit: int = Query(DEFAULT_LIMIT, ge=1, le=200),
    offset: int = Query(0, ge=0),
    search: str | None = None,
    admin: User = Depends(require_platform_admin),
    db: AsyncSession = Depends(get_db),
):
    users, total, membership_counts = await AdminService(db).list_users(limit=limit, offset=offset, search=search)
    items = [
        AdminUserResponse(
            id=u.id,
            email=u.email,
            full_name=u.full_name,
            email_verified=u.email_verified,
            is_active=u.is_active,
            is_superadmin=u.is_superadmin,
            last_login_at=u.last_login_at,
            created_at=u.created_at,
            workspace_count=membership_counts.get(u.id, 0),
        )
        for u in users
    ]
    return AdminUsersResponse(items=items, total=total, limit=limit, offset=offset)


@router.post("/users/{user_id}/suspend", response_model=AdminUserResponse)
async def suspend_user(
    user_id: uuid.UUID, admin: User = Depends(require_platform_admin), db: AsyncSession = Depends(get_db)
):
    user = await AdminService(db).suspend_user(user_id=user_id, actor=admin)
    return AdminUserResponse(
        id=user.id, email=user.email, full_name=user.full_name, email_verified=user.email_verified,
        is_active=user.is_active, is_superadmin=user.is_superadmin, last_login_at=user.last_login_at,
        created_at=user.created_at, workspace_count=0,
    )


@router.post("/users/{user_id}/unsuspend", response_model=AdminUserResponse)
async def unsuspend_user(
    user_id: uuid.UUID, admin: User = Depends(require_platform_admin), db: AsyncSession = Depends(get_db)
):
    user = await AdminService(db).unsuspend_user(user_id=user_id, actor=admin)
    return AdminUserResponse(
        id=user.id, email=user.email, full_name=user.full_name, email_verified=user.email_verified,
        is_active=user.is_active, is_superadmin=user.is_superadmin, last_login_at=user.last_login_at,
        created_at=user.created_at, workspace_count=0,
    )


@router.get("/workspaces", response_model=AdminWorkspacesResponse)
async def list_workspaces(
    limit: int = Query(DEFAULT_LIMIT, ge=1, le=200),
    offset: int = Query(0, ge=0),
    admin: User = Depends(require_platform_admin),
    db: AsyncSession = Depends(get_db),
):
    workspaces, total = await AdminService(db).list_workspaces(limit=limit, offset=offset)
    items = [
        AdminWorkspaceResponse(
            id=w.id,
            name=w.name,
            slug=w.slug,
            member_count=len(w.members),
            plan_key=w.subscription.plan.key if w.subscription else None,
            plan_name=w.subscription.plan.name if w.subscription else None,
            subscription_status=w.subscription.status.value if w.subscription else None,
            created_at=w.created_at,
        )
        for w in workspaces
    ]
    return AdminWorkspacesResponse(items=items, total=total, limit=limit, offset=offset)


@router.get("/subscriptions/overview", response_model=SubscriptionOverviewResponse)
async def subscription_overview(admin: User = Depends(require_platform_admin), db: AsyncSession = Depends(get_db)):
    return SubscriptionOverviewResponse(**await AdminService(db).subscription_overview())


@router.get("/usage/ai", response_model=AIUsageOverviewResponse)
async def ai_usage_overview(
    days: int = Query(30, ge=1, le=365), admin: User = Depends(require_platform_admin), db: AsyncSession = Depends(get_db)
):
    return AIUsageOverviewResponse(**await AdminService(db).ai_usage_overview(days=days))


@router.get("/database-connections", response_model=AdminConnectionsResponse)
async def list_database_connections(
    limit: int = Query(DEFAULT_LIMIT, ge=1, le=200),
    offset: int = Query(0, ge=0),
    admin: User = Depends(require_platform_admin),
    db: AsyncSession = Depends(get_db),
):
    connections, total = await AdminService(db).list_database_connections(limit=limit, offset=offset)
    items = [_connection_response(c) for c in connections]
    return AdminConnectionsResponse(items=items, total=total, limit=limit, offset=offset)


@router.get("/agents", response_model=list[AdminAgentResponse])
async def list_agents(admin: User = Depends(require_platform_admin), db: AsyncSession = Depends(get_db)):
    agents = await AdminService(db).list_agents()
    return [_agent_response(a) for a in agents]


@router.get("/failed-integrations", response_model=FailedIntegrationsResponse)
async def failed_integrations(admin: User = Depends(require_platform_admin), db: AsyncSession = Depends(get_db)):
    result = await AdminService(db).failed_integrations()
    return FailedIntegrationsResponse(
        failed_connections=[_connection_response(c) for c in result["failed_connections"]],
        disconnected_agents=[_agent_response(a) for a in result["disconnected_agents"]],
    )


@router.get("/alerts", response_model=AdminAlertsResponse)
async def list_alerts(
    limit: int = Query(DEFAULT_LIMIT, ge=1, le=200),
    offset: int = Query(0, ge=0),
    admin: User = Depends(require_platform_admin),
    db: AsyncSession = Depends(get_db),
):
    alerts, total = await AdminService(db).list_alerts(limit=limit, offset=offset)
    items = [
        AdminAlertResponse(
            id=a.id, workspace_id=a.workspace_id, workspace_name=a.workspace.name, alert_type=a.alert_type,
            severity=a.severity, title=a.title, message=a.message, is_read=a.is_read, created_at=a.created_at,
        )
        for a in alerts
    ]
    return AdminAlertsResponse(items=items, total=total, limit=limit, offset=offset)


@router.get("/error-logs", response_model=ErrorLogsResponse)
async def list_error_logs(
    limit: int = Query(DEFAULT_LIMIT, ge=1, le=200),
    offset: int = Query(0, ge=0),
    admin: User = Depends(require_platform_admin),
    db: AsyncSession = Depends(get_db),
):
    logs, total = await AdminService(db).list_error_logs(limit=limit, offset=offset)
    items = [ErrorLogResponse.model_validate(log, from_attributes=True) for log in logs]
    return ErrorLogsResponse(items=items, total=total, limit=limit, offset=offset)


@router.get("/audit-logs", response_model=AuditLogsResponse)
async def list_audit_logs(
    limit: int = Query(DEFAULT_LIMIT, ge=1, le=200),
    offset: int = Query(0, ge=0),
    admin: User = Depends(require_platform_admin),
    db: AsyncSession = Depends(get_db),
):
    logs, total = await AdminService(db).list_audit_logs(limit=limit, offset=offset)
    items = [
        AuditLogResponse(
            id=log.id,
            actor_email=log.actor.email if log.actor else None,
            workspace_name=log.workspace.name if log.workspace else None,
            action=log.action,
            target_type=log.target_type,
            target_id=log.target_id,
            context=log.context,
            ip_address=log.ip_address,
            created_at=log.created_at,
        )
        for log in logs
    ]
    return AuditLogsResponse(items=items, total=total, limit=limit, offset=offset)


@router.get("/system-health", response_model=SystemHealthResponse)
async def system_health(admin: User = Depends(require_platform_admin), db: AsyncSession = Depends(get_db)):
    return SystemHealthResponse(**await AdminService(db).system_health())
