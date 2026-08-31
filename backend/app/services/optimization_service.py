import uuid
from datetime import datetime, timezone

from fastapi import HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import decrypt_secret
from app.models.database_connection import DatabaseConnection
from app.models.optimization import Benchmark, OptimizationRecommendation
from app.models.subscription import Subscription
from app.repositories.optimization_repository import OptimizationRepository
from app.services import execution_plan_service
from app.services.ai import llm_client
from app.services.ai.evidence import build_evidence_bundle
from app.services.ai.llm_client import AIServiceUnavailableError
from app.services.ai.safety import derive_rollback_sql, is_create_index_statement, sanitize_recommendation
from app.services.customer_db import connect as connect_to_customer_db
from app.services.customer_db import format_connection_error
from app.services.usage_service import assert_can_generate_ai_recommendation, assert_subscription_usable, usage_period_start


class OptimizationService:
    def __init__(self, db: AsyncSession):
        self.db = db
        self.repo = OptimizationRepository(db)

    async def get_analysis_or_404(self, *, connection_id: uuid.UUID, analysis_id: uuid.UUID):
        analysis = await self.repo.get_analysis(connection_id=connection_id, analysis_id=analysis_id)
        if analysis is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Query analysis not found")
        return analysis

    async def generate_recommendation(
        self, *, workspace_id: uuid.UUID, analysis, subscription: Subscription
    ) -> OptimizationRecommendation:
        assert_subscription_usable(subscription)
        current_count = await self.repo.count_recommendations_since(
            workspace_id=workspace_id, since=usage_period_start(subscription)
        )
        assert_can_generate_ai_recommendation(subscription, current_count)

        evidence = await build_evidence_bundle(self.db, workspace_id, analysis)
        try:
            result = await llm_client.get_recommendation(evidence)
        except AIServiceUnavailableError as exc:
            raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc

        sanitized = sanitize_recommendation(result.recommendation)

        recommendation = OptimizationRecommendation(
            analysis_id=analysis.id,
            summary=sanitized.summary,
            root_causes=sanitized.root_causes,
            recommendations=sanitized.recommendations,
            optimized_sql=sanitized.optimized_sql,
            index_recommendations=[i.model_dump() for i in sanitized.index_recommendations],
            tradeoffs=sanitized.tradeoffs,
            risks=sanitized.risks,
            confidence=sanitized.confidence,
            requires_benchmark=sanitized.requires_benchmark,
            model=result.model,
            input_tokens=result.input_tokens,
            output_tokens=result.output_tokens,
            estimated_cost_usd=result.estimated_cost_usd,
        )
        await self.repo.create_recommendation(recommendation)
        await self.db.commit()
        return recommendation

    async def list_recommendations(self, analysis_id: uuid.UUID) -> list[OptimizationRecommendation]:
        return await self.repo.list_recommendations(analysis_id)

    async def get_recommendation_or_404(
        self, *, analysis_id: uuid.UUID, recommendation_id: uuid.UUID
    ) -> OptimizationRecommendation:
        recommendation = await self.repo.get_recommendation(analysis_id=analysis_id, recommendation_id=recommendation_id)
        if recommendation is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Recommendation not found")
        return recommendation

    async def benchmark_rewrite(
        self, *, connection: DatabaseConnection, analysis, recommendation: OptimizationRecommendation, subscription: Subscription
    ) -> Benchmark:
        assert_subscription_usable(subscription)
        if not recommendation.optimized_sql:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="This recommendation has no rewritten query to benchmark")

        password = decrypt_secret(connection.encrypted_password)
        try:
            before = await execution_plan_service.explain_query(connection, password, analysis.raw_sql)
            after = await execution_plan_service.explain_query(connection, password, recommendation.optimized_sql)
        except Exception as exc:  # noqa: BLE001
            raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=format_connection_error(exc)) from exc

        improvement_pct = _improvement_pct(before.execution_time_ms, after.execution_time_ms)

        benchmark = Benchmark(
            recommendation_id=recommendation.id,
            kind="rewrite",
            applied_sql=None,
            rollback_sql=None,
            before_execution_time_ms=before.execution_time_ms,
            after_execution_time_ms=after.execution_time_ms,
            before_plan_json=before.plan,
            after_plan_json=after.plan,
            improvement_pct=improvement_pct,
        )
        await self.repo.create_benchmark(benchmark)
        await self.db.commit()
        return benchmark

    async def apply_index(
        self,
        *,
        connection: DatabaseConnection,
        analysis,
        recommendation: OptimizationRecommendation,
        subscription: Subscription,
        create_index_sql: str,
        approved: bool,
        user_id: uuid.UUID,
    ) -> Benchmark:
        assert_subscription_usable(subscription)

        if not approved:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Applying an index to a customer database requires explicit human approval.",
            )

        reviewed_sql = {idx["create_index_sql"] for idx in recommendation.index_recommendations}
        if create_index_sql not in reviewed_sql:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="This index statement wasn't part of the reviewed recommendation.",
            )
        if not is_create_index_statement(create_index_sql):
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Only CREATE INDEX statements can be applied.")

        password = decrypt_secret(connection.encrypted_password)
        try:
            before = await execution_plan_service.explain_query(connection, password, analysis.raw_sql)

            aconn = await connect_to_customer_db(connection, password, statement_timeout_ms=60_000)
            try:
                await aconn.execute(create_index_sql)
            finally:
                await aconn.close()

            after = await execution_plan_service.explain_query(connection, password, analysis.raw_sql)
        except Exception as exc:  # noqa: BLE001
            raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=format_connection_error(exc)) from exc

        improvement_pct = _improvement_pct(before.execution_time_ms, after.execution_time_ms)

        benchmark = Benchmark(
            recommendation_id=recommendation.id,
            kind="index",
            applied_sql=create_index_sql,
            rollback_sql=derive_rollback_sql(create_index_sql),
            before_execution_time_ms=before.execution_time_ms,
            after_execution_time_ms=after.execution_time_ms,
            before_plan_json=before.plan,
            after_plan_json=after.plan,
            improvement_pct=improvement_pct,
            approved_by_user_id=user_id,
            approved_at=datetime.now(timezone.utc),
        )
        await self.repo.create_benchmark(benchmark)
        await self.db.commit()
        return benchmark


def _improvement_pct(before_ms: float | None, after_ms: float | None) -> float | None:
    if before_ms is None or after_ms is None or before_ms <= 0:
        return None
    return round((before_ms - after_ms) / before_ms * 100, 2)
