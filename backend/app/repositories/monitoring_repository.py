import uuid
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.monitoring import Alert, PerformanceRegression
from app.models.query_intelligence import QueryFingerprint, QueryMetric


class MonitoringRepository:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def get_recent_metrics(self, fingerprint_id: uuid.UUID, limit: int = 10) -> list[QueryMetric]:
        result = await self.db.execute(
            select(QueryMetric)
            .where(QueryMetric.fingerprint_id == fingerprint_id)
            .order_by(QueryMetric.collected_at.desc())
            .limit(limit)
        )
        return list(result.scalars().all())

    async def get_unresolved_regression(
        self, *, connection_id: uuid.UUID, fingerprint_id: uuid.UUID
    ) -> PerformanceRegression | None:
        result = await self.db.execute(
            select(PerformanceRegression).where(
                PerformanceRegression.connection_id == connection_id,
                PerformanceRegression.fingerprint_id == fingerprint_id,
                PerformanceRegression.resolved.is_(False),
            )
        )
        return result.scalar_one_or_none()

    async def create_regression(self, regression: PerformanceRegression) -> PerformanceRegression:
        self.db.add(regression)
        await self.db.flush()
        return regression

    async def resolve_regression(self, regression: PerformanceRegression, resolved_at: datetime) -> None:
        regression.resolved = True
        regression.resolved_at = resolved_at
        await self.db.flush()

    async def list_regressions(self, connection_id: uuid.UUID, *, include_resolved: bool = False) -> list[PerformanceRegression]:
        query = select(PerformanceRegression).where(PerformanceRegression.connection_id == connection_id).options(
            selectinload(PerformanceRegression.fingerprint)
        )
        if not include_resolved:
            query = query.where(PerformanceRegression.resolved.is_(False))
        query = query.order_by(PerformanceRegression.detected_at.desc())
        result = await self.db.execute(query)
        return list(result.scalars().all())

    async def create_alert(self, alert: Alert) -> Alert:
        self.db.add(alert)
        await self.db.flush()
        return alert

    async def list_alerts(self, workspace_id: uuid.UUID, *, unread_only: bool = False, limit: int = 100) -> list[Alert]:
        query = select(Alert).where(Alert.workspace_id == workspace_id)
        if unread_only:
            query = query.where(Alert.is_read.is_(False))
        query = query.order_by(Alert.created_at.desc()).limit(limit)
        result = await self.db.execute(query)
        return list(result.scalars().all())

    async def get_alert(self, *, workspace_id: uuid.UUID, alert_id: uuid.UUID) -> Alert | None:
        result = await self.db.execute(
            select(Alert).where(Alert.id == alert_id, Alert.workspace_id == workspace_id)
        )
        return result.scalar_one_or_none()

    async def all_fingerprints_for_connection(self, connection_id: uuid.UUID) -> list[QueryFingerprint]:
        result = await self.db.execute(select(QueryFingerprint).where(QueryFingerprint.connection_id == connection_id))
        return list(result.scalars().all())
