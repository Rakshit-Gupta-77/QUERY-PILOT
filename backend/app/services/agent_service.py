"""Business logic for private Go agents (spec: no DB credentials to the SaaS
backend, outbound-only agent->backend communication, secure agent auth,
strict operation allowlist, no arbitrary Gemini SQL execution).

The backend never initiates a connection to an agent — every interaction here
is the agent calling us (enroll, heartbeat, push stats, poll for/complete
commands). Query stats arrive pre-collected (the agent ran the same
pg_stat_statements query app.services.query_stats_service runs for
direct-connect databases, just against its own local database), so ingestion
here reuses the exact same fingerprinting/upsert/regression-detection path
direct-connect collection uses — the downstream pipeline can't tell the two
modes apart."""

import uuid
from datetime import datetime, timezone

import jwt as pyjwt
from fastapi import HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import (
    TokenType,
    decode_token,
    extract_api_key_prefix,
    generate_api_key,
    verify_api_key,
)
from app.models.agent import Agent, AgentCommand
from app.models.database_connection import DatabaseConnection
from app.models.query_intelligence import QueryMetric
from app.repositories.agent_repository import AgentRepository
from app.repositories.query_intelligence_repository import QueryIntelligenceRepository
from app.repositories.workspace_repository import WorkspaceRepository
from app.services import sql_intelligence
from app.services.sql_intelligence import SqlParseError

# An agent must heartbeat at least this often to be considered CONNECTED —
# a multiple of the agent's own heartbeat interval (30s, see agent/main.go),
# so one missed beat from transient network jitter doesn't flip the status.
STALE_AFTER_SECONDS = 120


def status_for(agent: Agent) -> str:
    if agent.last_seen_at is None:
        return "PENDING"
    age = (datetime.now(timezone.utc) - agent.last_seen_at).total_seconds()
    return "CONNECTED" if age <= STALE_AFTER_SECONDS else "DISCONNECTED"


class AgentService:
    def __init__(self, db: AsyncSession):
        self.db = db
        self.repo = AgentRepository(db)
        self.workspaces = WorkspaceRepository(db)

    async def enroll(self, *, enrollment_token: str) -> tuple[Agent, str]:
        try:
            payload = decode_token(enrollment_token, TokenType.AGENT_ENROLLMENT)
        except pyjwt.PyJWTError as exc:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or expired enrollment token") from exc

        connection_id = uuid.UUID(payload["connection_id"])
        full_key, prefix, key_hash = generate_api_key()

        existing = await self.repo.get_by_connection(connection_id)
        if existing is not None:
            existing.key_prefix = prefix
            existing.hashed_api_key = key_hash
            await self.db.commit()
            return existing, full_key

        agent = Agent(
            workspace_id=uuid.UUID(payload["workspace_id"]),
            connection_id=connection_id,
            key_prefix=prefix,
            hashed_api_key=key_hash,
        )
        await self.repo.create(agent)
        await self.db.commit()
        return agent, full_key

    async def authenticate(self, *, api_key: str) -> Agent:
        prefix = extract_api_key_prefix(api_key)
        candidates = await self.repo.list_by_prefix(prefix)
        for candidate in candidates:
            if verify_api_key(api_key, candidate.hashed_api_key):
                return candidate
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid agent API key")

    async def record_heartbeat(
        self, agent: Agent, *, version: str, postgres_version: str | None, pg_stat_statements_available: bool
    ) -> None:
        await self.repo.touch_heartbeat(
            agent,
            version=version,
            postgres_version=postgres_version,
            pg_stat_statements_available=pg_stat_statements_available,
            seen_at=datetime.now(timezone.utc),
        )
        await self.db.commit()

    async def ingest_query_stats(self, agent: Agent, stats: list[dict]) -> int:
        repo = QueryIntelligenceRepository(self.db)
        now = datetime.now(timezone.utc)
        ingested = 0

        for stat in stats:
            try:
                fingerprint_text = sql_intelligence.fingerprint_sql(stat["query"])
            except SqlParseError:
                continue  # same tolerance direct-connect collection uses for unparseable fragments
            fingerprint_hash = sql_intelligence.fingerprint_hash(fingerprint_text)

            fingerprint = await repo.upsert_fingerprint(
                connection_id=agent.connection_id,
                fingerprint_hash=fingerprint_hash,
                fingerprint_text=fingerprint_text,
                sample_query=stat["query"],
                seen_at=now,
            )
            await repo.add_metric(
                QueryMetric(
                    fingerprint_id=fingerprint.id,
                    calls=stat["calls"],
                    total_exec_time_ms=stat["total_exec_time_ms"],
                    mean_exec_time_ms=stat["mean_exec_time_ms"],
                    min_exec_time_ms=stat["min_exec_time_ms"],
                    max_exec_time_ms=stat["max_exec_time_ms"],
                    rows=stat["rows"],
                    shared_blks_hit=stat.get("shared_blks_hit", 0),
                    shared_blks_read=stat.get("shared_blks_read", 0),
                    collected_at=now,
                )
            )
            ingested += 1

        await self.db.commit()

        if ingested:
            from app.services.monitoring_service import MonitoringService

            connection = await self.db.get(DatabaseConnection, agent.connection_id)
            owner_email = await self.workspaces.get_owner_email(agent.workspace_id)
            await MonitoringService(self.db).detect_regressions_for_connection(
                connection, agent.workspace_id, workspace_notify_email=owner_email
            )

        return ingested

    async def enqueue_explain(self, agent: Agent, *, sql: str, user_id: uuid.UUID) -> AgentCommand:
        try:
            parsed = sql_intelligence.parse(sql)
        except SqlParseError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

        safety = sql_intelligence.classify_safety(parsed)
        if safety != sql_intelligence.SqlSafetyClass.SAFE_READ:
            # The agent only ever executes EXPLAIN, never the statement itself, so this
            # isn't a mutation-safety issue — it's scope: v1 only supports analyzing reads.
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Only read-only SELECT statements can be analyzed through a private agent in this version.",
            )

        command = AgentCommand(
            agent_id=agent.id, requested_by_user_id=user_id, command_type="EXPLAIN", sql_text=sql, status="PENDING"
        )
        await self.repo.create_command(command)
        await self.db.commit()
        return command

    async def list_pending_commands(self, agent: Agent) -> list[AgentCommand]:
        return await self.repo.list_pending_commands(agent.id)

    async def get_command_or_404(self, *, agent_id: uuid.UUID, command_id: uuid.UUID) -> AgentCommand:
        command = await self.repo.get_command(agent_id=agent_id, command_id=command_id)
        if command is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Command not found")
        return command

    async def submit_command_result(
        self,
        agent: Agent,
        *,
        command_id: uuid.UUID,
        succeeded: bool,
        plan_json: dict | None,
        planning_time_ms: float | None,
        execution_time_ms: float | None,
        error: str | None,
    ) -> AgentCommand:
        command = await self.get_command_or_404(agent_id=agent.id, command_id=command_id)
        if command.status != "PENDING":
            return command  # already completed — agent retried a stale poll result, ignore

        command.status = "COMPLETED" if succeeded else "FAILED"
        command.result_plan_json = plan_json
        command.planning_time_ms = planning_time_ms
        command.execution_time_ms = execution_time_ms
        command.error = error
        command.completed_at = datetime.now(timezone.utc)

        if succeeded and plan_json is not None:
            from app.models.query_intelligence import QueryAnalysis

            findings = []
            try:
                parsed = sql_intelligence.parse(command.sql_text)
                fingerprint_text = sql_intelligence.fingerprint_sql(command.sql_text)
                from app.services import rule_engine

                findings = [f.to_dict() for f in rule_engine.evaluate(plan_json, parsed)]
            except SqlParseError:
                fingerprint_text = command.sql_text

            analysis = QueryAnalysis(
                connection_id=agent.connection_id,
                created_by_user_id=command.requested_by_user_id,
                raw_sql=command.sql_text,
                fingerprint_text=fingerprint_text,
                safety_class="SAFE_READ",
                executed=True,
                plan_json=plan_json,
                findings_json=findings,
                planning_time_ms=planning_time_ms,
                execution_time_ms=execution_time_ms,
            )
            self.db.add(analysis)

        await self.db.commit()
        return command

    async def list_for_workspace(self, workspace_id: uuid.UUID) -> list[Agent]:
        return await self.repo.list_for_workspace(workspace_id)
