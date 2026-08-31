import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.github_connection import GitHubConnection


class GitHubConnectionRepository:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def get_for_workspace(self, workspace_id: uuid.UUID) -> GitHubConnection | None:
        result = await self.db.execute(select(GitHubConnection).where(GitHubConnection.workspace_id == workspace_id))
        return result.scalar_one_or_none()

    async def upsert(
        self,
        *,
        workspace_id: uuid.UUID,
        installation_id: int,
        account_login: str,
        account_type: str,
        connected_by_user_id: uuid.UUID,
    ) -> GitHubConnection:
        existing = await self.get_for_workspace(workspace_id)
        if existing is not None:
            existing.installation_id = installation_id
            existing.account_login = account_login
            existing.account_type = account_type
            existing.connected_by_user_id = connected_by_user_id
            await self.db.flush()
            return existing

        connection = GitHubConnection(
            workspace_id=workspace_id,
            installation_id=installation_id,
            account_login=account_login,
            account_type=account_type,
            connected_by_user_id=connected_by_user_id,
        )
        self.db.add(connection)
        await self.db.flush()
        return connection

    async def delete(self, connection: GitHubConnection) -> None:
        await self.db.delete(connection)
        await self.db.flush()
