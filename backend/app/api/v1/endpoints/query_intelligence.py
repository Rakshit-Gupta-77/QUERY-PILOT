import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, get_workspace_membership, require_role
from app.core.database import get_db
from app.models.enums import WorkspaceRole
from app.models.user import User
from app.models.workspace import WorkspaceMember
from app.repositories.workspace_repository import WorkspaceRepository
from app.schemas.query_intelligence import (
    AnalyzeQueryRequest,
    CollectStatsResponse,
    QueryAnalysisResponse,
    QueryStatResponse,
)
from app.services.database_connection_service import DatabaseConnectionService
from app.services.query_intelligence_service import QueryIntelligenceService

router = APIRouter(prefix="/workspaces/{workspace_id}/databases/{connection_id}", tags=["query-intelligence"])


async def _get_connection_and_subscription(workspace_id: uuid.UUID, connection_id: uuid.UUID, db: AsyncSession):
    connection = await DatabaseConnectionService(db).get_or_404(workspace_id=workspace_id, connection_id=connection_id)
    subscription = await WorkspaceRepository(db).get_subscription(workspace_id)
    if subscription is None:
        raise HTTPException(status_code=status.HTTP_402_PAYMENT_REQUIRED, detail="This workspace has no subscription")
    return connection, subscription


@router.post("/analyze", response_model=QueryAnalysisResponse, status_code=status.HTTP_201_CREATED)
async def analyze_query(
    workspace_id: uuid.UUID,
    connection_id: uuid.UUID,
    payload: AnalyzeQueryRequest,
    membership: WorkspaceMember = Depends(require_role(WorkspaceRole.DEVELOPER)),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    connection, subscription = await _get_connection_and_subscription(workspace_id, connection_id, db)
    return await QueryIntelligenceService(db).analyze(
        connection=connection,
        subscription=subscription,
        sql=payload.sql,
        user_id=user.id,
        workspace_id=workspace_id,
    )


@router.get("/analyses", response_model=list[QueryAnalysisResponse])
async def list_analyses(
    workspace_id: uuid.UUID,
    connection_id: uuid.UUID,
    membership: WorkspaceMember = Depends(get_workspace_membership),
    db: AsyncSession = Depends(get_db),
):
    await DatabaseConnectionService(db).get_or_404(workspace_id=workspace_id, connection_id=connection_id)
    return await QueryIntelligenceService(db).list_analyses(connection_id)


@router.get("/analyses/{analysis_id}", response_model=QueryAnalysisResponse)
async def get_analysis(
    workspace_id: uuid.UUID,
    connection_id: uuid.UUID,
    analysis_id: uuid.UUID,
    membership: WorkspaceMember = Depends(get_workspace_membership),
    db: AsyncSession = Depends(get_db),
):
    await DatabaseConnectionService(db).get_or_404(workspace_id=workspace_id, connection_id=connection_id)
    return await QueryIntelligenceService(db).get_analysis_or_404(connection_id=connection_id, analysis_id=analysis_id)


@router.post("/query-stats/collect", response_model=CollectStatsResponse)
async def collect_query_stats(
    workspace_id: uuid.UUID,
    connection_id: uuid.UUID,
    membership: WorkspaceMember = Depends(require_role(WorkspaceRole.DEVELOPER)),
    db: AsyncSession = Depends(get_db),
):
    connection, subscription = await _get_connection_and_subscription(workspace_id, connection_id, db)
    count = await QueryIntelligenceService(db).collect_stats(
        connection=connection, subscription=subscription, workspace_id=workspace_id
    )
    return CollectStatsResponse(collected_count=count)


@router.get("/query-stats", response_model=list[QueryStatResponse])
async def list_query_stats(
    workspace_id: uuid.UUID,
    connection_id: uuid.UUID,
    membership: WorkspaceMember = Depends(get_workspace_membership),
    db: AsyncSession = Depends(get_db),
):
    await DatabaseConnectionService(db).get_or_404(workspace_id=workspace_id, connection_id=connection_id)
    rows = await QueryIntelligenceService(db).list_query_stats(connection_id)
    return [
        QueryStatResponse(
            fingerprint_hash=fingerprint.fingerprint_hash,
            fingerprint_text=fingerprint.fingerprint_text,
            sample_query=fingerprint.sample_query,
            calls=metric.calls if metric else 0,
            total_exec_time_ms=metric.total_exec_time_ms if metric else 0.0,
            mean_exec_time_ms=metric.mean_exec_time_ms if metric else 0.0,
            min_exec_time_ms=metric.min_exec_time_ms if metric else 0.0,
            max_exec_time_ms=metric.max_exec_time_ms if metric else 0.0,
            rows=metric.rows if metric else 0,
            shared_blks_hit=metric.shared_blks_hit if metric else 0,
            shared_blks_read=metric.shared_blks_read if metric else 0,
            collected_at=metric.collected_at if metric else fingerprint.last_seen_at,
        )
        for fingerprint, metric in rows
    ]
