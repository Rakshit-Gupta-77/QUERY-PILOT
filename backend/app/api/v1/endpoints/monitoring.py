import uuid

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_workspace_membership
from app.core.database import get_db
from app.models.workspace import WorkspaceMember
from app.schemas.monitoring import AlertResponse, CategoryScoreResponse, HealthScoreResponse, RegressionResponse
from app.services import health_score_service
from app.services.database_connection_service import DatabaseConnectionService
from app.services.monitoring_service import MonitoringService

alerts_router = APIRouter(prefix="/workspaces/{workspace_id}/alerts", tags=["monitoring"])
connection_monitoring_router = APIRouter(
    prefix="/workspaces/{workspace_id}/databases/{connection_id}", tags=["monitoring"]
)


@alerts_router.get("", response_model=list[AlertResponse])
async def list_alerts(
    workspace_id: uuid.UUID,
    unread_only: bool = False,
    membership: WorkspaceMember = Depends(get_workspace_membership),
    db: AsyncSession = Depends(get_db),
):
    return await MonitoringService(db).list_alerts(workspace_id, unread_only=unread_only)


@alerts_router.post("/{alert_id}/read", response_model=AlertResponse)
async def mark_alert_read(
    workspace_id: uuid.UUID,
    alert_id: uuid.UUID,
    membership: WorkspaceMember = Depends(get_workspace_membership),
    db: AsyncSession = Depends(get_db),
):
    return await MonitoringService(db).mark_alert_read(workspace_id=workspace_id, alert_id=alert_id)


@connection_monitoring_router.get("/regressions", response_model=list[RegressionResponse])
async def list_regressions(
    workspace_id: uuid.UUID,
    connection_id: uuid.UUID,
    membership: WorkspaceMember = Depends(get_workspace_membership),
    db: AsyncSession = Depends(get_db),
):
    await DatabaseConnectionService(db).get_or_404(workspace_id=workspace_id, connection_id=connection_id)
    return await MonitoringService(db).list_regressions(connection_id)


@connection_monitoring_router.get("/health-score", response_model=HealthScoreResponse)
async def get_health_score(
    workspace_id: uuid.UUID,
    connection_id: uuid.UUID,
    membership: WorkspaceMember = Depends(get_workspace_membership),
    db: AsyncSession = Depends(get_db),
):
    await DatabaseConnectionService(db).get_or_404(workspace_id=workspace_id, connection_id=connection_id)
    result = await health_score_service.compute_health_score(
        db, workspace_id=workspace_id, connection_id=connection_id
    )
    return HealthScoreResponse(
        overall=result.overall,
        categories={k: CategoryScoreResponse(score=v.score, explanation=v.explanation) for k, v in result.categories.items()},
    )
