import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, get_workspace_membership, require_role
from app.core.database import get_db
from app.models.enums import WorkspaceRole
from app.models.user import User
from app.models.workspace import WorkspaceMember
from app.repositories.database_connection_repository import DatabaseConnectionRepository
from app.repositories.workspace_repository import WorkspaceRepository
from app.schemas.optimization import (
    ApplyIndexRequest,
    BenchmarkResponse,
    BenchmarkRewriteRequest,
    RecommendationResponse,
)
from app.services.optimization_service import OptimizationService

router = APIRouter(
    prefix="/workspaces/{workspace_id}/databases/{connection_id}/analyses/{analysis_id}",
    tags=["optimization"],
)


async def _load_context(workspace_id: uuid.UUID, connection_id: uuid.UUID, analysis_id: uuid.UUID, db: AsyncSession):
    connection = await DatabaseConnectionRepository(db).get(workspace_id=workspace_id, connection_id=connection_id)
    if connection is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Database connection not found")
    subscription = await WorkspaceRepository(db).get_subscription(workspace_id)
    if subscription is None:
        raise HTTPException(status_code=status.HTTP_402_PAYMENT_REQUIRED, detail="This workspace has no subscription")
    service = OptimizationService(db)
    analysis = await service.get_analysis_or_404(connection_id=connection_id, analysis_id=analysis_id)
    return connection, subscription, analysis, service


@router.post("/recommendations", response_model=RecommendationResponse, status_code=status.HTTP_201_CREATED)
async def generate_recommendation(
    workspace_id: uuid.UUID,
    connection_id: uuid.UUID,
    analysis_id: uuid.UUID,
    membership: WorkspaceMember = Depends(require_role(WorkspaceRole.DEVELOPER)),
    db: AsyncSession = Depends(get_db),
):
    _connection, subscription, analysis, service = await _load_context(workspace_id, connection_id, analysis_id, db)
    return await service.generate_recommendation(workspace_id=workspace_id, analysis=analysis, subscription=subscription)


@router.get("/recommendations", response_model=list[RecommendationResponse])
async def list_recommendations(
    workspace_id: uuid.UUID,
    connection_id: uuid.UUID,
    analysis_id: uuid.UUID,
    membership: WorkspaceMember = Depends(get_workspace_membership),
    db: AsyncSession = Depends(get_db),
):
    _connection, _subscription, _analysis, service = await _load_context(workspace_id, connection_id, analysis_id, db)
    return await service.list_recommendations(analysis_id)


@router.post(
    "/recommendations/{recommendation_id}/benchmark/rewrite",
    response_model=BenchmarkResponse,
    status_code=status.HTTP_201_CREATED,
)
async def benchmark_rewrite(
    workspace_id: uuid.UUID,
    connection_id: uuid.UUID,
    analysis_id: uuid.UUID,
    recommendation_id: uuid.UUID,
    payload: BenchmarkRewriteRequest,
    membership: WorkspaceMember = Depends(require_role(WorkspaceRole.DEVELOPER)),
    db: AsyncSession = Depends(get_db),
):
    connection, subscription, analysis, service = await _load_context(workspace_id, connection_id, analysis_id, db)
    recommendation = await service.get_recommendation_or_404(analysis_id=analysis_id, recommendation_id=recommendation_id)
    if payload.optimized_sql != recommendation.optimized_sql:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="This isn't the rewrite that was reviewed")
    return await service.benchmark_rewrite(connection=connection, analysis=analysis, recommendation=recommendation, subscription=subscription)


@router.post(
    "/recommendations/{recommendation_id}/benchmark/apply-index",
    response_model=BenchmarkResponse,
    status_code=status.HTTP_201_CREATED,
)
async def apply_index(
    workspace_id: uuid.UUID,
    connection_id: uuid.UUID,
    analysis_id: uuid.UUID,
    recommendation_id: uuid.UUID,
    payload: ApplyIndexRequest,
    membership: WorkspaceMember = Depends(require_role(WorkspaceRole.ADMIN)),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    connection, subscription, analysis, service = await _load_context(workspace_id, connection_id, analysis_id, db)
    recommendation = await service.get_recommendation_or_404(analysis_id=analysis_id, recommendation_id=recommendation_id)
    return await service.apply_index(
        connection=connection,
        analysis=analysis,
        recommendation=recommendation,
        subscription=subscription,
        create_index_sql=payload.create_index_sql,
        approved=payload.approved,
        user_id=user.id,
    )
