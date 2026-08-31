import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.slack_connection import SlackConnection


class SlackConnectionRepository:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def get_for_workspace(self, workspace_id: uuid.UUID) -> SlackConnection | None:
        result = await self.db.execute(select(SlackConnection).where(SlackConnection.workspace_id == workspace_id))
        return result.scalar_one_or_none()

    async def upsert(
        self,
        *,
        workspace_id: uuid.UUID,
        team_id: str,
        team_name: str,
        bot_user_id: str,
        encrypted_bot_token: str,
        connected_by_user_id: uuid.UUID,
    ) -> SlackConnection:
        existing = await self.get_for_workspace(workspace_id)
        if existing is not None:
            existing.team_id = team_id
            existing.team_name = team_name
            existing.bot_user_id = bot_user_id
            existing.encrypted_bot_token = encrypted_bot_token
            existing.connected_by_user_id = connected_by_user_id
            await self.db.flush()
            return existing

        connection = SlackConnection(
            workspace_id=workspace_id,
            team_id=team_id,
            team_name=team_name,
            bot_user_id=bot_user_id,
            encrypted_bot_token=encrypted_bot_token,
            connected_by_user_id=connected_by_user_id,
        )
        self.db.add(connection)
        await self.db.flush()
        return connection

    async def delete(self, connection: SlackConnection) -> None:
        await self.db.delete(connection)
        await self.db.flush()
