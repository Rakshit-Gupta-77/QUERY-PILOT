import uuid
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import JSON, BigInteger, Boolean, DateTime, Float, ForeignKey, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.mixins import TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from app.models.database_connection import DatabaseConnection
    from app.models.user import User


class QueryFingerprint(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """A normalized, parameterized query shape (spec sections 17/31). Query
    Analyses and pg_stat_statements-collected metrics both hang off this so
    the same logical query is tracked as one thing over time."""

    __tablename__ = "query_fingerprints"
    __table_args__ = (UniqueConstraint("connection_id", "fingerprint_hash", name="uq_query_fingerprint"),)

    connection_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("database_connections.id", ondelete="CASCADE"), nullable=False, index=True
    )
    fingerprint_hash: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    fingerprint_text: Mapped[str] = mapped_column(Text, nullable=False)
    sample_query: Mapped[str] = mapped_column(Text, nullable=False)
    first_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    metrics: Mapped[list["QueryMetric"]] = relationship(back_populates="fingerprint", cascade="all, delete-orphan")


class QueryMetric(Base, UUIDPrimaryKeyMixin):
    """One pg_stat_statements snapshot for a fingerprint at collection time.
    pg_stat_statements counters are cumulative, so each collection is stored as
    its own row — this is what later regression detection (spec section 30)
    compares across time."""

    __tablename__ = "query_metrics"

    fingerprint_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("query_fingerprints.id", ondelete="CASCADE"), nullable=False, index=True
    )
    calls: Mapped[int] = mapped_column(BigInteger, nullable=False)
    total_exec_time_ms: Mapped[float] = mapped_column(Float, nullable=False)
    mean_exec_time_ms: Mapped[float] = mapped_column(Float, nullable=False)
    min_exec_time_ms: Mapped[float] = mapped_column(Float, nullable=False)
    max_exec_time_ms: Mapped[float] = mapped_column(Float, nullable=False)
    rows: Mapped[int] = mapped_column(BigInteger, nullable=False)
    shared_blks_hit: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    shared_blks_read: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    collected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)

    fingerprint: Mapped["QueryFingerprint"] = relationship(back_populates="metrics")


class QueryAnalysis(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """The persisted result of an "Analyze query" action (spec sections 19-21):
    the SQL submitted, its execution plan (if run), and the rule-engine findings."""

    __tablename__ = "query_analyses"

    connection_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("database_connections.id", ondelete="CASCADE"), nullable=False, index=True
    )
    created_by_user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=False)

    raw_sql: Mapped[str] = mapped_column(Text, nullable=False)
    fingerprint_text: Mapped[str] = mapped_column(Text, nullable=False)
    safety_class: Mapped[str] = mapped_column(String(32), nullable=False)
    executed: Mapped[bool] = mapped_column(Boolean, nullable=False)
    plan_json: Mapped[dict] = mapped_column(JSON, nullable=False)
    findings_json: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    planning_time_ms: Mapped[float | None] = mapped_column(Float, nullable=True)
    execution_time_ms: Mapped[float | None] = mapped_column(Float, nullable=True)

    connection: Mapped["DatabaseConnection"] = relationship()
    created_by: Mapped["User"] = relationship()
