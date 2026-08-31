import uuid
from datetime import datetime, timezone

from fastapi import HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import decrypt_secret
from app.models.database_connection import DatabaseConnection
from app.models.query_intelligence import QueryAnalysis, QueryMetric
from app.models.subscription import Subscription
from app.repositories.query_intelligence_repository import QueryIntelligenceRepository
from app.services import execution_plan_service, query_stats_service, rule_engine, sql_intelligence
from app.services.execution_plan_service import UnsafeToExplainError
from app.services.sql_intelligence import SqlParseError
from app.services.usage_service import assert_can_analyze_query, assert_subscription_usable, usage_period_start


class QueryIntelligenceService:
    def __init__(self, db: AsyncSession):
        self.db = db
        self.repo = QueryIntelligenceRepository(db)

    async def analyze(
        self,
        *,
        connection: DatabaseConnection,
        subscription: Subscription,
        sql: str,
        user_id: uuid.UUID,
        workspace_id: uuid.UUID,
    ) -> QueryAnalysis:
        assert_subscription_usable(subscription)
        if connection.connection_mode == "AGENT":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Analyze this connection's queries from the Agent tab — it's managed by a private agent.",
            )
        current_count = await self.repo.count_analyses_since(
            workspace_id=workspace_id, since=usage_period_start(subscription)
        )
        assert_can_analyze_query(subscription, current_count)

        try:
            parsed = sql_intelligence.parse(sql)
        except SqlParseError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

        password = decrypt_secret(connection.encrypted_password)
        try:
            explain_result = await execution_plan_service.explain_query(connection, password, sql)
        except UnsafeToExplainError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
        except Exception as exc:  # noqa: BLE001 -- driver raises many exception types
            from app.services.customer_db import format_connection_error

            raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=format_connection_error(exc)) from exc

        findings = rule_engine.evaluate(explain_result.plan, parsed)
        fingerprint_text = sql_intelligence.fingerprint_sql(sql)

        analysis = QueryAnalysis(
            connection_id=connection.id,
            created_by_user_id=user_id,
            raw_sql=sql,
            fingerprint_text=fingerprint_text,
            safety_class=explain_result.safety_class.value,
            executed=explain_result.executed,
            plan_json=explain_result.plan,
            findings_json=[f.to_dict() for f in findings],
            planning_time_ms=explain_result.planning_time_ms,
            execution_time_ms=explain_result.execution_time_ms,
        )
        await self.repo.create_analysis(analysis)
        await self.db.commit()
        return analysis

    async def get_analysis_or_404(self, *, connection_id: uuid.UUID, analysis_id: uuid.UUID) -> QueryAnalysis:
        analysis = await self.repo.get_analysis(connection_id=connection_id, analysis_id=analysis_id)
        if analysis is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Query analysis not found")
        return analysis

    async def list_analyses(self, connection_id: uuid.UUID) -> list[QueryAnalysis]:
        return await self.repo.list_analyses(connection_id)

    async def collect_stats(
        self, *, connection: DatabaseConnection, subscription: Subscription, workspace_id: uuid.UUID
    ) -> int:
        assert_subscription_usable(subscription)
        if connection.connection_mode == "AGENT":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="This connection's query stats are collected by its private agent automatically.",
            )
        if not connection.pg_stat_statements_available:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="pg_stat_statements is not installed on this database. Enable the extension to collect query stats.",
            )

        password = decrypt_secret(connection.encrypted_password)
        try:
            stats = await query_stats_service.collect_query_stats(connection, password)
        except Exception as exc:  # noqa: BLE001
            from app.services.customer_db import format_connection_error

            raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=format_connection_error(exc)) from exc

        now = datetime.now(timezone.utc)
        for stat in stats:
            fingerprint = await self.repo.upsert_fingerprint(
                connection_id=connection.id,
                fingerprint_hash=stat.fingerprint_hash,
                fingerprint_text=stat.fingerprint,
                sample_query=stat.sample_query,
                seen_at=now,
            )
            await self.repo.add_metric(
                QueryMetric(
                    fingerprint_id=fingerprint.id,
                    calls=stat.calls,
                    total_exec_time_ms=stat.total_exec_time_ms,
                    mean_exec_time_ms=stat.mean_exec_time_ms,
                    min_exec_time_ms=stat.min_exec_time_ms,
                    max_exec_time_ms=stat.max_exec_time_ms,
                    rows=stat.rows,
                    shared_blks_hit=stat.shared_blks_hit,
                    shared_blks_read=stat.shared_blks_read,
                    collected_at=now,
                )
            )
        await self.db.commit()

        from app.repositories.workspace_repository import WorkspaceRepository
        from app.services.monitoring_service import MonitoringService

        owner_email = await WorkspaceRepository(self.db).get_owner_email(workspace_id)
        await MonitoringService(self.db).detect_regressions_for_connection(
            connection, workspace_id, workspace_notify_email=owner_email
        )

        return len(stats)

    async def list_query_stats(self, connection_id: uuid.UUID):
        return await self.repo.list_fingerprints_with_latest_metric(connection_id)
