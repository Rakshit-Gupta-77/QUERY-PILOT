"""Regression detection, health scoring, and alerts (spec sections 30/32/34).

Regression detection uses INCREMENTAL deltas between consecutive
pg_stat_statements snapshots, not raw mean_exec_time_ms. pg_stat_statements'
mean/total columns are cumulative since the extension was last reset, so two
snapshots' raw means mostly reflect old history diluting anything recent — a
real regression can hide in that average for a long time. Subtracting
consecutive snapshots' calls/total_exec_time isolates the true average
latency for just the queries that ran between those two collections."""

import uuid
from dataclasses import dataclass
from datetime import datetime, timezone

from fastapi import HTTPException, status

from app.models.database_connection import DatabaseConnection
from app.models.monitoring import Alert, PerformanceRegression
from app.models.query_intelligence import QueryMetric
from app.repositories.monitoring_repository import MonitoringRepository
from app.services.email_service import email_service
from app.services.slack.notification_service import notify_if_enabled

REGRESSION_THRESHOLD_PCT = 50.0
MIN_INCREMENTAL_CALLS = 5  # ignore windows with too little traffic to be statistically meaningful


@dataclass
class RegressionCheck:
    baseline_mean_ms: float
    current_mean_ms: float
    increase_pct: float
    severity: str


def _incremental(older: QueryMetric, newer: QueryMetric) -> tuple[float, int] | None:
    delta_calls = newer.calls - older.calls
    if delta_calls < MIN_INCREMENTAL_CALLS:
        return None
    delta_time_ms = newer.total_exec_time_ms - older.total_exec_time_ms
    return delta_time_ms / delta_calls, delta_calls


def _severity_for(increase_pct: float) -> str:
    if increase_pct >= 200:
        return "CRITICAL"
    if increase_pct >= 100:
        return "HIGH"
    return "MEDIUM"


def check_for_regression(metrics_desc: list[QueryMetric]) -> RegressionCheck | None:
    """metrics_desc must be ordered newest-first. Needs at least 3 snapshots:
    two to form the 'current' incremental window, one more to form the
    'baseline' window to compare it against."""
    if len(metrics_desc) < 3:
        return None

    current = _incremental(metrics_desc[1], metrics_desc[0])
    baseline = _incremental(metrics_desc[2], metrics_desc[1])
    if current is None or baseline is None:
        return None

    current_mean_ms, _ = current
    baseline_mean_ms, _ = baseline
    if baseline_mean_ms <= 0:
        return None

    increase_pct = (current_mean_ms - baseline_mean_ms) / baseline_mean_ms * 100
    if increase_pct < REGRESSION_THRESHOLD_PCT:
        return None

    return RegressionCheck(
        baseline_mean_ms=baseline_mean_ms,
        current_mean_ms=current_mean_ms,
        increase_pct=round(increase_pct, 1),
        severity=_severity_for(increase_pct),
    )


class MonitoringService:
    def __init__(self, db):
        self.db = db
        self.repo = MonitoringRepository(db)

    async def detect_regressions_for_connection(
        self, connection: DatabaseConnection, workspace_id: uuid.UUID, workspace_notify_email: str | None = None
    ) -> list[PerformanceRegression]:
        detected: list[PerformanceRegression] = []
        fingerprints = await self.repo.all_fingerprints_for_connection(connection.id)

        for fingerprint in fingerprints:
            metrics = await self.repo.get_recent_metrics(fingerprint.id, limit=5)
            check = check_for_regression(metrics)

            existing = await self.repo.get_unresolved_regression(
                connection_id=connection.id, fingerprint_id=fingerprint.id
            )
            if check is None:
                if existing is not None:
                    await self.repo.resolve_regression(existing, datetime.now(timezone.utc))
                continue
            if existing is not None:
                continue  # already alerted; don't spam on every collection

            regression = PerformanceRegression(
                connection_id=connection.id,
                fingerprint_id=fingerprint.id,
                baseline_mean_ms=round(check.baseline_mean_ms, 3),
                current_mean_ms=round(check.current_mean_ms, 3),
                increase_pct=check.increase_pct,
                severity=check.severity,
                detected_at=datetime.now(timezone.utc),
            )
            await self.repo.create_regression(regression)
            detected.append(regression)

            await self._create_alert(
                workspace_id=workspace_id,
                connection_id=connection.id,
                alert_type="REGRESSION",
                severity=check.severity,
                title=f"Performance regression: {connection.name}",
                message=(
                    f"A query on '{connection.name}' got {check.increase_pct:.0f}% slower — "
                    f"{check.baseline_mean_ms:.1f}ms to {check.current_mean_ms:.1f}ms. "
                    f"Fingerprint: {fingerprint.fingerprint_text[:200]}"
                ),
                notify_email=workspace_notify_email,
            )

        return detected

    async def create_connection_failure_alert(
        self, *, workspace_id: uuid.UUID, connection: DatabaseConnection, error: str, notify_email: str | None = None
    ) -> Alert:
        return await self._create_alert(
            workspace_id=workspace_id,
            connection_id=connection.id,
            alert_type="CONNECTION_FAILURE",
            severity="HIGH",
            title=f"Database connection failed: {connection.name}",
            message=f"QueryPilot could not connect to '{connection.name}': {error}",
            notify_email=notify_email,
        )

    async def create_payment_failed_alert(
        self, *, workspace_id: uuid.UUID, notify_email: str | None = None
    ) -> Alert:
        return await self._create_alert(
            workspace_id=workspace_id,
            connection_id=None,
            alert_type="PAYMENT_FAILED",
            severity="HIGH",
            title="Payment failed",
            message="Your most recent QueryPilot subscription payment failed. Update your payment method to avoid losing access.",
            notify_email=notify_email,
        )

    async def _create_alert(
        self,
        *,
        workspace_id: uuid.UUID,
        connection_id: uuid.UUID | None,
        alert_type: str,
        severity: str,
        title: str,
        message: str,
        notify_email: str | None,
    ) -> Alert:
        alert = Alert(
            workspace_id=workspace_id,
            connection_id=connection_id,
            alert_type=alert_type,
            severity=severity,
            title=title,
            message=message,
        )
        await self.repo.create_alert(alert)
        await self.db.commit()
        if notify_email and severity in ("HIGH", "CRITICAL"):
            email_service.send_critical_alert_email(to=notify_email, title=title, message=message)
        await notify_if_enabled(self.db, workspace_id=workspace_id, alert_type=alert_type, title=title, message=message)
        return alert

    async def list_alerts(self, workspace_id: uuid.UUID, *, unread_only: bool = False) -> list[Alert]:
        return await self.repo.list_alerts(workspace_id, unread_only=unread_only)

    async def mark_alert_read(self, *, workspace_id: uuid.UUID, alert_id: uuid.UUID) -> Alert:
        alert = await self.repo.get_alert(workspace_id=workspace_id, alert_id=alert_id)
        if alert is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Alert not found")
        alert.is_read = True
        await self.db.commit()
        return alert

    async def list_regressions(self, connection_id: uuid.UUID) -> list[PerformanceRegression]:
        return await self.repo.list_regressions(connection_id)
