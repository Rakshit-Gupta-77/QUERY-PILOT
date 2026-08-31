import uuid

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.database_connection import DatabaseConnection, DiscoveredTable


class DatabaseConnectionRepository:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def create(self, connection: DatabaseConnection) -> DatabaseConnection:
        self.db.add(connection)
        await self.db.flush()
        return connection

    async def get(self, *, workspace_id: uuid.UUID, connection_id: uuid.UUID) -> DatabaseConnection | None:
        result = await self.db.execute(
            select(DatabaseConnection).where(
                DatabaseConnection.id == connection_id, DatabaseConnection.workspace_id == workspace_id
            )
        )
        return result.scalar_one_or_none()

    async def get_with_schema(self, *, workspace_id: uuid.UUID, connection_id: uuid.UUID) -> DatabaseConnection | None:
        result = await self.db.execute(
            select(DatabaseConnection)
            .where(DatabaseConnection.id == connection_id, DatabaseConnection.workspace_id == workspace_id)
            .options(
                selectinload(DatabaseConnection.tables).selectinload(DiscoveredTable.columns),
                selectinload(DatabaseConnection.tables).selectinload(DiscoveredTable.indexes),
                selectinload(DatabaseConnection.tables).selectinload(DiscoveredTable.foreign_keys),
            )
        )
        return result.scalar_one_or_none()

    async def count_for_workspace(self, workspace_id: uuid.UUID) -> int:
        result = await self.db.execute(
            select(func.count(DatabaseConnection.id)).where(DatabaseConnection.workspace_id == workspace_id)
        )
        return result.scalar_one()

    async def list_for_workspace(self, workspace_id: uuid.UUID) -> list[tuple[DatabaseConnection, int]]:
        result = await self.db.execute(
            select(DatabaseConnection, func.count(DiscoveredTable.id))
            .outerjoin(DiscoveredTable, DiscoveredTable.connection_id == DatabaseConnection.id)
            .where(DatabaseConnection.workspace_id == workspace_id)
            .group_by(DatabaseConnection.id)
            .order_by(DatabaseConnection.created_at)
        )
        return [(row[0], row[1]) for row in result.all()]

    async def delete(self, connection: DatabaseConnection) -> None:
        await self.db.delete(connection)
        await self.db.flush()

    async def replace_schema(self, connection_id: uuid.UUID, tables: list[DiscoveredTable]) -> None:
        await self.db.execute(delete(DiscoveredTable).where(DiscoveredTable.connection_id == connection_id))
        for table in tables:
            self.db.add(table)
        await self.db.flush()
