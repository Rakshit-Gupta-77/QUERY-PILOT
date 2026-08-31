import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_workspace_membership, require_role
from app.core.database import get_db
from app.models.enums import WorkspaceRole
from app.models.subscription import Subscription
from app.models.workspace import WorkspaceMember
from app.repositories.database_connection_repository import DatabaseConnectionRepository
from app.repositories.workspace_repository import WorkspaceRepository
from app.schemas.database import (
    CreateDatabaseConnectionRequest,
    DatabaseConnectionResponse,
    DiscoveredTableResponse,
    TestConnectionResponse,
)
from app.services.database_connection_service import DatabaseConnectionService

router = APIRouter(prefix="/workspaces/{workspace_id}/databases", tags=["databases"])


async def _get_subscription_or_402(workspace_id: uuid.UUID, db: AsyncSession) -> Subscription:
    subscription = await WorkspaceRepository(db).get_subscription(workspace_id)
    if subscription is None:
        raise HTTPException(status_code=status.HTTP_402_PAYMENT_REQUIRED, detail="This workspace has no subscription")
    return subscription


@router.get("", response_model=list[DatabaseConnectionResponse])
async def list_connections(
    workspace_id: uuid.UUID,
    membership: WorkspaceMember = Depends(get_workspace_membership),
    db: AsyncSession = Depends(get_db),
):
    rows = await DatabaseConnectionRepository(db).list_for_workspace(workspace_id)
    return [
        DatabaseConnectionResponse.model_validate(connection, from_attributes=True).model_copy(
            update={"table_count": table_count}
        )
        for connection, table_count in rows
    ]


@router.post("", response_model=DatabaseConnectionResponse, status_code=status.HTTP_201_CREATED)
async def create_connection(
    workspace_id: uuid.UUID,
    payload: CreateDatabaseConnectionRequest,
    membership: WorkspaceMember = Depends(require_role(WorkspaceRole.ADMIN)),
    db: AsyncSession = Depends(get_db),
):
    subscription = await _get_subscription_or_402(workspace_id, db)
    connection = await DatabaseConnectionService(db).create(
        workspace_id=workspace_id, subscription=subscription, payload=payload
    )
    return connection


@router.post("/{connection_id}/test", response_model=TestConnectionResponse)
async def test_connection(
    workspace_id: uuid.UUID,
    connection_id: uuid.UUID,
    membership: WorkspaceMember = Depends(require_role(WorkspaceRole.ADMIN)),
    db: AsyncSession = Depends(get_db),
):
    subscription = await _get_subscription_or_402(workspace_id, db)
    service = DatabaseConnectionService(db)
    connection = await service.get_or_404(workspace_id=workspace_id, connection_id=connection_id)
    return await service.test(connection=connection, subscription=subscription, workspace_id=workspace_id)


@router.post("/{connection_id}/discover", response_model=DatabaseConnectionResponse)
async def discover_schema(
    workspace_id: uuid.UUID,
    connection_id: uuid.UUID,
    membership: WorkspaceMember = Depends(require_role(WorkspaceRole.ADMIN)),
    db: AsyncSession = Depends(get_db),
):
    subscription = await _get_subscription_or_402(workspace_id, db)
    service = DatabaseConnectionService(db)
    connection = await service.get_or_404(workspace_id=workspace_id, connection_id=connection_id)
    connection, table_count = await service.discover(connection=connection, subscription=subscription)
    response = DatabaseConnectionResponse.model_validate(connection, from_attributes=True)
    response.table_count = table_count
    return response


@router.get("/{connection_id}/schema", response_model=list[DiscoveredTableResponse])
async def get_schema(
    workspace_id: uuid.UUID,
    connection_id: uuid.UUID,
    membership: WorkspaceMember = Depends(get_workspace_membership),
    db: AsyncSession = Depends(get_db),
):
    connection = await DatabaseConnectionRepository(db).get_with_schema(
        workspace_id=workspace_id, connection_id=connection_id
    )
    if connection is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Database connection not found")
    return connection.tables


@router.delete("/{connection_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_connection(
    workspace_id: uuid.UUID,
    connection_id: uuid.UUID,
    membership: WorkspaceMember = Depends(require_role(WorkspaceRole.ADMIN)),
    db: AsyncSession = Depends(get_db),
):
    service = DatabaseConnectionService(db)
    connection = await service.get_or_404(workspace_id=workspace_id, connection_id=connection_id)
    await service.delete(connection)
