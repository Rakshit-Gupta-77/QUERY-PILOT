import uuid
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, get_workspace_membership, require_role
from app.api.agent_deps import get_current_agent
from app.core.database import get_db
from app.core.security import create_agent_enrollment_token
from app.models.agent import Agent
from app.models.enums import WorkspaceRole
from app.models.user import User
from app.models.workspace import WorkspaceMember
from app.repositories.workspace_repository import WorkspaceRepository
from app.schemas.agent import (
    AgentCommandResponse,
    AgentCommandStatusResponse,
    AgentEnrollmentResponse,
    AgentStatusResponse,
    CreateAgentConnectionRequest,
    EnqueueExplainRequest,
    EnrollRequest,
    EnrollResponse,
    HeartbeatRequest,
    SubmitCommandResultRequest,
    SubmitQueryStatsRequest,
    SubmitQueryStatsResponse,
)
from app.services.agent_service import AgentService, status_for
from app.services.database_connection_service import DatabaseConnectionService

router = APIRouter(prefix="/workspaces/{workspace_id}/agents", tags=["agents"])
agent_router = APIRouter(prefix="/agent", tags=["agents"])


def _to_status_response(agent: Agent) -> AgentStatusResponse:
    return AgentStatusResponse(
        id=agent.id,
        connection_id=agent.connection_id,
        status=status_for(agent),
        agent_version=agent.agent_version,
        postgres_version=agent.postgres_version,
        pg_stat_statements_available=agent.pg_stat_statements_available,
        last_seen_at=agent.last_seen_at,
    )


async def _get_subscription_or_402(workspace_id: uuid.UUID, db: AsyncSession):
    subscription = await WorkspaceRepository(db).get_subscription(workspace_id)
    if subscription is None:
        raise HTTPException(status_code=status.HTTP_402_PAYMENT_REQUIRED, detail="This workspace has no subscription")
    return subscription


@router.post("/connections", response_model=AgentEnrollmentResponse, status_code=status.HTTP_201_CREATED)
async def create_agent_connection(
    workspace_id: uuid.UUID,
    payload: CreateAgentConnectionRequest,
    membership: WorkspaceMember = Depends(require_role(WorkspaceRole.ADMIN)),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    subscription = await _get_subscription_or_402(workspace_id, db)
    if not subscription.plan.private_agent_available:
        raise HTTPException(
            status_code=status.HTTP_402_PAYMENT_REQUIRED,
            detail=f"The private agent isn't available on your {subscription.plan.name} plan.",
        )

    connection = await DatabaseConnectionService(db).create_agent_connection(
        workspace_id=workspace_id,
        subscription=subscription,
        name=payload.name,
        host=payload.host,
        port=payload.port,
        database_name=payload.database_name,
        username=payload.username,
    )
    enrollment_token = create_agent_enrollment_token(
        str(user.id), workspace_id=str(workspace_id), connection_id=str(connection.id)
    )
    return AgentEnrollmentResponse(connection_id=connection.id, enrollment_token=enrollment_token)


@router.get("", response_model=list[AgentStatusResponse])
async def list_agents(
    workspace_id: uuid.UUID,
    membership: WorkspaceMember = Depends(get_workspace_membership),
    db: AsyncSession = Depends(get_db),
):
    agents = await AgentService(db).list_for_workspace(workspace_id)
    return [_to_status_response(a) for a in agents]


@router.post("/{connection_id}/rotate", response_model=AgentEnrollmentResponse)
async def rotate_agent_enrollment(
    workspace_id: uuid.UUID,
    connection_id: uuid.UUID,
    membership: WorkspaceMember = Depends(require_role(WorkspaceRole.ADMIN)),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await DatabaseConnectionService(db).get_or_404(workspace_id=workspace_id, connection_id=connection_id)
    enrollment_token = create_agent_enrollment_token(
        str(user.id), workspace_id=str(workspace_id), connection_id=str(connection_id)
    )
    return AgentEnrollmentResponse(connection_id=connection_id, enrollment_token=enrollment_token)


@router.post("/{connection_id}/analyze", response_model=AgentCommandStatusResponse, status_code=status.HTTP_202_ACCEPTED)
async def enqueue_agent_analyze(
    workspace_id: uuid.UUID,
    connection_id: uuid.UUID,
    payload: EnqueueExplainRequest,
    membership: WorkspaceMember = Depends(require_role(WorkspaceRole.DEVELOPER)),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await DatabaseConnectionService(db).get_or_404(workspace_id=workspace_id, connection_id=connection_id)
    service = AgentService(db)
    agent = await service.repo.get_by_connection(connection_id)
    if agent is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No agent enrolled for this connection")
    command = await service.enqueue_explain(agent, sql=payload.sql, user_id=user.id)
    return AgentCommandStatusResponse(id=command.id, status=command.status)


@router.get("/{connection_id}/analyze/{command_id}", response_model=AgentCommandStatusResponse)
async def get_agent_analyze_status(
    workspace_id: uuid.UUID,
    connection_id: uuid.UUID,
    command_id: uuid.UUID,
    membership: WorkspaceMember = Depends(get_workspace_membership),
    db: AsyncSession = Depends(get_db),
):
    service = AgentService(db)
    agent = await service.repo.get_by_connection(connection_id)
    if agent is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No agent enrolled for this connection")
    command = await service.get_command_or_404(agent_id=agent.id, command_id=command_id)
    return AgentCommandStatusResponse(id=command.id, status=command.status, error=command.error)


@agent_router.post("/enroll", response_model=EnrollResponse)
async def enroll_agent(payload: EnrollRequest, db: AsyncSession = Depends(get_db)):
    agent, api_key = await AgentService(db).enroll(enrollment_token=payload.enrollment_token)
    return EnrollResponse(agent_id=agent.id, api_key=api_key)


@agent_router.post("/heartbeat", status_code=status.HTTP_204_NO_CONTENT)
async def agent_heartbeat(
    payload: HeartbeatRequest,
    agent: Agent = Depends(get_current_agent),
    db: AsyncSession = Depends(get_db),
):
    await AgentService(db).record_heartbeat(
        agent,
        version=payload.version,
        postgres_version=payload.postgres_version,
        pg_stat_statements_available=payload.pg_stat_statements_available,
    )


@agent_router.post("/query-stats", response_model=SubmitQueryStatsResponse)
async def agent_submit_query_stats(
    payload: SubmitQueryStatsRequest,
    agent: Agent = Depends(get_current_agent),
    db: AsyncSession = Depends(get_db),
):
    ingested = await AgentService(db).ingest_query_stats(agent, [s.model_dump() for s in payload.stats])
    return SubmitQueryStatsResponse(ingested_count=ingested)


@agent_router.get("/commands", response_model=list[AgentCommandResponse])
async def agent_list_commands(agent: Agent = Depends(get_current_agent), db: AsyncSession = Depends(get_db)):
    commands = await AgentService(db).list_pending_commands(agent)
    return [AgentCommandResponse.model_validate(c, from_attributes=True) for c in commands]


@agent_router.post("/commands/{command_id}/result", status_code=status.HTTP_204_NO_CONTENT)
async def agent_submit_command_result(
    command_id: uuid.UUID,
    payload: SubmitCommandResultRequest,
    agent: Agent = Depends(get_current_agent),
    db: AsyncSession = Depends(get_db),
):
    await AgentService(db).submit_command_result(
        agent,
        command_id=command_id,
        succeeded=payload.succeeded,
        plan_json=payload.plan_json,
        planning_time_ms=payload.planning_time_ms,
        execution_time_ms=payload.execution_time_ms,
        error=payload.error,
    )
