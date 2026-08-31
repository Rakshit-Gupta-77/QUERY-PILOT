import uuid
from datetime import datetime, timezone

from fastapi import HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import decrypt_secret, encrypt_secret
from app.models.database_connection import DatabaseConnection
from app.models.enums import ConnectionTestStatus
from app.models.subscription import Subscription
from app.repositories.database_connection_repository import DatabaseConnectionRepository
from app.schemas.database import CreateDatabaseConnectionRequest, TestConnectionResponse
from app.services import discovery_service
from app.services.usage_service import assert_can_add_database, assert_subscription_usable


class DatabaseConnectionService:
    def __init__(self, db: AsyncSession):
        self.db = db
        self.connections = DatabaseConnectionRepository(db)

    async def create(
        self, *, workspace_id: uuid.UUID, subscription: Subscription, payload: CreateDatabaseConnectionRequest
    ) -> DatabaseConnection:
        current_count = await self.connections.count_for_workspace(workspace_id)
        assert_can_add_database(subscription, current_count)

        connection = DatabaseConnection(
            workspace_id=workspace_id,
            name=payload.name,
            host=payload.host,
            port=payload.port,
            database_name=payload.database_name,
            username=payload.username,
            encrypted_password=encrypt_secret(payload.password),
            ssl_mode=payload.ssl_mode,
        )
        await self.connections.create(connection)
        await self.db.commit()
        return connection

    async def create_agent_connection(
        self, *, workspace_id: uuid.UUID, subscription: Subscription, name: str, host: str, port: int, database_name: str, username: str
    ) -> DatabaseConnection:
        """Agent-mode: credentials never reach the backend. host/port/username
        here are only for display in the dashboard — the agent connects to its
        local database using its own local config, never anything we send it."""
        current_count = await self.connections.count_for_workspace(workspace_id)
        assert_can_add_database(subscription, current_count)

        connection = DatabaseConnection(
            workspace_id=workspace_id,
            name=name,
            host=host,
            port=port,
            database_name=database_name,
            username=username,
            encrypted_password=encrypt_secret(""),
            connection_mode="AGENT",
        )
        await self.connections.create(connection)
        await self.db.commit()
        return connection

    async def get_or_404(self, *, workspace_id: uuid.UUID, connection_id: uuid.UUID) -> DatabaseConnection:
        connection = await self.connections.get(workspace_id=workspace_id, connection_id=connection_id)
        if connection is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Database connection not found")
        return connection

    async def test(self, *, connection: DatabaseConnection, subscription: Subscription, workspace_id: uuid.UUID) -> TestConnectionResponse:
        assert_subscription_usable(subscription)
        if connection.connection_mode == "AGENT":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="This connection is managed by a private agent — its status is reported by the agent's own heartbeat.",
            )
        was_previously_healthy = connection.last_test_status == ConnectionTestStatus.SUCCESS
        password = decrypt_secret(connection.encrypted_password)
        result = await discovery_service.test_connection(connection, password)

        connection.last_tested_at = datetime.now(timezone.utc)
        connection.last_test_status = ConnectionTestStatus.SUCCESS if result.success else ConnectionTestStatus.FAILED
        connection.last_test_error = result.error
        if result.success:
            connection.postgres_version = result.postgres_version
            connection.pg_stat_statements_available = result.pg_stat_statements_available
        await self.db.commit()

        if not result.success and was_previously_healthy:
            # Only alert on a transition from healthy -> failing — a typo while
            # someone is still setting up the connection shouldn't page anyone.
            from app.repositories.workspace_repository import WorkspaceRepository
            from app.services.monitoring_service import MonitoringService

            owner_email = await WorkspaceRepository(self.db).get_owner_email(workspace_id)
            await MonitoringService(self.db).create_connection_failure_alert(
                workspace_id=workspace_id, connection=connection, error=result.error or "unknown error", notify_email=owner_email
            )

        return TestConnectionResponse(
            success=result.success,
            postgres_version=result.postgres_version,
            pg_stat_statements_available=result.pg_stat_statements_available,
            error=result.error,
        )

    async def discover(self, *, connection: DatabaseConnection, subscription: Subscription) -> tuple[DatabaseConnection, int]:
        assert_subscription_usable(subscription)
        if connection.connection_mode == "AGENT":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Schema discovery isn't available yet for private-agent-managed connections.",
            )
        if connection.last_test_status != ConnectionTestStatus.SUCCESS:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Test this connection successfully before running schema discovery.",
            )

        password = decrypt_secret(connection.encrypted_password)
        try:
            tables = await discovery_service.discover_schema(connection, password)
        except Exception as exc:  # noqa: BLE001 -- driver raises many exception types
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY, detail=discovery_service.format_connection_error(exc)
            ) from exc
        await self.connections.replace_schema(connection.id, tables)

        connection.last_discovered_at = datetime.now(timezone.utc)
        await self.db.commit()
        return connection, len(tables)

    async def delete(self, connection: DatabaseConnection) -> None:
        await self.connections.delete(connection)
        await self.db.commit()
