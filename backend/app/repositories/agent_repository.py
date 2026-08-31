import uuid
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.agent import Agent, AgentCommand


class AgentRepository:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def get_by_connection(self, connection_id: uuid.UUID) -> Agent | None:
        result = await self.db.execute(select(Agent).where(Agent.connection_id == connection_id))
        return result.scalar_one_or_none()

    async def get_by_id(self, agent_id: uuid.UUID) -> Agent | None:
        return await self.db.get(Agent, agent_id)

    async def list_by_prefix(self, key_prefix: str) -> list[Agent]:
        result = await self.db.execute(select(Agent).where(Agent.key_prefix == key_prefix))
        return list(result.scalars().all())

    async def list_for_workspace(self, workspace_id: uuid.UUID) -> list[Agent]:
        result = await self.db.execute(
            select(Agent).where(Agent.workspace_id == workspace_id).options(selectinload(Agent.connection))
        )
        return list(result.scalars().all())

    async def create(self, agent: Agent) -> Agent:
        self.db.add(agent)
        await self.db.flush()
        return agent

    async def touch_heartbeat(
        self, agent: Agent, *, version: str, postgres_version: str | None, pg_stat_statements_available: bool, seen_at: datetime
    ) -> None:
        agent.agent_version = version
        agent.postgres_version = postgres_version
        agent.pg_stat_statements_available = pg_stat_statements_available
        agent.last_seen_at = seen_at
        await self.db.flush()

    async def create_command(self, command: AgentCommand) -> AgentCommand:
        self.db.add(command)
        await self.db.flush()
        return command

    async def get_command(self, *, agent_id: uuid.UUID, command_id: uuid.UUID) -> AgentCommand | None:
        result = await self.db.execute(
            select(AgentCommand).where(AgentCommand.id == command_id, AgentCommand.agent_id == agent_id)
        )
        return result.scalar_one_or_none()

    async def list_pending_commands(self, agent_id: uuid.UUID) -> list[AgentCommand]:
        result = await self.db.execute(
            select(AgentCommand)
            .where(AgentCommand.agent_id == agent_id, AgentCommand.status == "PENDING")
            .order_by(AgentCommand.created_at)
        )
        return list(result.scalars().all())
