import uuid
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, String, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.mixins import TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from app.models.database_connection import DatabaseConnection
    from app.models.query_intelligence import QueryFingerprint
    from app.models.workspace import Workspace


class PerformanceRegression(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """A detected latency regression for one query fingerprint (spec section 30).
    baseline/current are real mean_exec_time_ms values from collected
    QueryMetric snapshots — never estimated."""

    __tablename__ = "performance_regressions"

    connection_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("database_connections.id", ondelete="CASCADE"), nullable=False, index=True
    )
    fingerprint_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("query_fingerprints.id", ondelete="CASCADE"), nullable=False, index=True
    )
    baseline_mean_ms: Mapped[float] = mapped_column(Float, nullable=False)
    current_mean_ms: Mapped[float] = mapped_column(Float, nullable=False)
    increase_pct: Mapped[float] = mapped_column(Float, nullable=False)
    severity: Mapped[str] = mapped_column(String(16), nullable=False)
    detected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    resolved: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    connection: Mapped["DatabaseConnection"] = relationship()
    fingerprint: Mapped["QueryFingerprint"] = relationship()


class Alert(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """An in-app (and optionally emailed) notification (spec section 34).
    Always generated from a real detected condition — never synthetic."""

    __tablename__ = "alerts"

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True
    )
    connection_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("database_connections.id", ondelete="CASCADE"), nullable=True, index=True
    )
    alert_type: Mapped[str] = mapped_column(String(32), nullable=False)
    severity: Mapped[str] = mapped_column(String(16), nullable=False)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    is_read: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    workspace: Mapped["Workspace"] = relationship()
    connection: Mapped["DatabaseConnection | None"] = relationship()
