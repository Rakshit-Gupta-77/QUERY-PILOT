import uuid
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.database_connection import DatabaseConnection
from app.models.query_intelligence import QueryAnalysis, QueryFingerprint, QueryMetric


class QueryIntelligenceRepository:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def get_fingerprint(self, *, connection_id: uuid.UUID, fingerprint_hash: str) -> QueryFingerprint | None:
        result = await self.db.execute(
            select(QueryFingerprint).where(
                QueryFingerprint.connection_id == connection_id,
                QueryFingerprint.fingerprint_hash == fingerprint_hash,
            )
        )
        return result.scalar_one_or_none()

    async def upsert_fingerprint(
        self, *, connection_id: uuid.UUID, fingerprint_hash: str, fingerprint_text: str, sample_query: str, seen_at: datetime
    ) -> QueryFingerprint:
        existing = await self.get_fingerprint(connection_id=connection_id, fingerprint_hash=fingerprint_hash)
        if existing:
            existing.last_seen_at = seen_at
            existing.sample_query = sample_query
            await self.db.flush()
            return existing
        fingerprint = QueryFingerprint(
            connection_id=connection_id,
            fingerprint_hash=fingerprint_hash,
            fingerprint_text=fingerprint_text,
            sample_query=sample_query,
            first_seen_at=seen_at,
            last_seen_at=seen_at,
        )
        self.db.add(fingerprint)
        await self.db.flush()
        return fingerprint

    async def add_metric(self, metric: QueryMetric) -> None:
        self.db.add(metric)
        await self.db.flush()

    async def list_fingerprints_with_latest_metric(self, connection_id: uuid.UUID) -> list[tuple[QueryFingerprint, QueryMetric | None]]:
        latest_ids_subquery = (
            select(QueryMetric.fingerprint_id, func.max(QueryMetric.collected_at).label("latest"))
            .group_by(QueryMetric.fingerprint_id)
            .subquery()
        )
        result = await self.db.execute(
            select(QueryFingerprint, QueryMetric)
            .where(QueryFingerprint.connection_id == connection_id)
            .outerjoin(
                latest_ids_subquery,
                latest_ids_subquery.c.fingerprint_id == QueryFingerprint.id,
            )
            .outerjoin(
                QueryMetric,
                (QueryMetric.fingerprint_id == latest_ids_subquery.c.fingerprint_id)
                & (QueryMetric.collected_at == latest_ids_subquery.c.latest),
            )
            .order_by(QueryMetric.total_exec_time_ms.desc().nulls_last())
        )
        return [(row[0], row[1]) for row in result.all()]

    async def create_analysis(self, analysis: QueryAnalysis) -> QueryAnalysis:
        self.db.add(analysis)
        await self.db.flush()
        return analysis

    async def list_analyses(self, connection_id: uuid.UUID, limit: int = 50) -> list[QueryAnalysis]:
        result = await self.db.execute(
            select(QueryAnalysis)
            .where(QueryAnalysis.connection_id == connection_id)
            .order_by(QueryAnalysis.created_at.desc())
            .limit(limit)
        )
        return list(result.scalars().all())

    async def get_analysis(self, *, connection_id: uuid.UUID, analysis_id: uuid.UUID) -> QueryAnalysis | None:
        result = await self.db.execute(
            select(QueryAnalysis)
            .where(QueryAnalysis.id == analysis_id, QueryAnalysis.connection_id == connection_id)
            .options(selectinload(QueryAnalysis.created_by))
        )
        return result.scalar_one_or_none()

    async def count_analyses_since(self, *, workspace_id: uuid.UUID, since: datetime) -> int:
        result = await self.db.execute(
            select(func.count(QueryAnalysis.id))
            .join(DatabaseConnection, DatabaseConnection.id == QueryAnalysis.connection_id)
            .where(DatabaseConnection.workspace_id == workspace_id, QueryAnalysis.created_at >= since)
        )
        return result.scalar_one()
