import uuid
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.database_connection import DatabaseConnection
from app.models.optimization import Benchmark, OptimizationRecommendation
from app.models.query_intelligence import QueryAnalysis


class OptimizationRepository:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def get_analysis(self, *, connection_id: uuid.UUID, analysis_id: uuid.UUID) -> QueryAnalysis | None:
        result = await self.db.execute(
            select(QueryAnalysis).where(QueryAnalysis.id == analysis_id, QueryAnalysis.connection_id == connection_id)
        )
        return result.scalar_one_or_none()

    async def create_recommendation(self, recommendation: OptimizationRecommendation) -> OptimizationRecommendation:
        self.db.add(recommendation)
        await self.db.flush()
        return recommendation

    async def get_recommendation(
        self, *, analysis_id: uuid.UUID, recommendation_id: uuid.UUID
    ) -> OptimizationRecommendation | None:
        result = await self.db.execute(
            select(OptimizationRecommendation).where(
                OptimizationRecommendation.id == recommendation_id,
                OptimizationRecommendation.analysis_id == analysis_id,
            )
        )
        return result.scalar_one_or_none()

    async def list_recommendations(self, analysis_id: uuid.UUID) -> list[OptimizationRecommendation]:
        result = await self.db.execute(
            select(OptimizationRecommendation)
            .where(OptimizationRecommendation.analysis_id == analysis_id)
            .order_by(OptimizationRecommendation.created_at.desc())
        )
        return list(result.scalars().all())

    async def create_benchmark(self, benchmark: Benchmark) -> Benchmark:
        self.db.add(benchmark)
        await self.db.flush()
        return benchmark

    async def get_recommendation_by_id(self, recommendation_id: uuid.UUID) -> OptimizationRecommendation | None:
        return await self.db.get(OptimizationRecommendation, recommendation_id)

    async def count_recommendations_since(self, *, workspace_id: uuid.UUID, since: datetime) -> int:
        result = await self.db.execute(
            select(func.count(OptimizationRecommendation.id))
            .join(QueryAnalysis, QueryAnalysis.id == OptimizationRecommendation.analysis_id)
            .join(DatabaseConnection, DatabaseConnection.id == QueryAnalysis.connection_id)
            .where(DatabaseConnection.workspace_id == workspace_id, OptimizationRecommendation.created_at >= since)
        )
        return result.scalar_one()
