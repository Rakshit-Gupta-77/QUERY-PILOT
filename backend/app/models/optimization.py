import uuid
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import JSON, Boolean, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.mixins import TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from app.models.query_intelligence import QueryAnalysis
    from app.models.user import User


class OptimizationRecommendation(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """A single AI-generated recommendation for one QueryAnalysis (spec
    sections 22-25). Tracks token usage/cost per section 52/75 — AI calls are
    not free, and this is what lets the business compute gross margin."""

    __tablename__ = "optimization_recommendations"

    analysis_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("query_analyses.id", ondelete="CASCADE"), nullable=False, index=True
    )

    summary: Mapped[str] = mapped_column(Text, nullable=False)
    root_causes: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    recommendations: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    optimized_sql: Mapped[str | None] = mapped_column(Text, nullable=True)
    index_recommendations: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    tradeoffs: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    risks: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    confidence: Mapped[float] = mapped_column(Float, nullable=False)
    requires_benchmark: Mapped[bool] = mapped_column(Boolean, nullable=False)

    model: Mapped[str] = mapped_column(String(64), nullable=False)
    input_tokens: Mapped[int] = mapped_column(Integer, nullable=False)
    output_tokens: Mapped[int] = mapped_column(Integer, nullable=False)
    estimated_cost_usd: Mapped[float] = mapped_column(Float, nullable=False)

    analysis: Mapped["QueryAnalysis"] = relationship()
    benchmarks: Mapped[list["Benchmark"]] = relationship(back_populates="recommendation", cascade="all, delete-orphan")


class Benchmark(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """A real, measured before/after comparison (spec sections 26/27). Numbers
    here are only ever written after an actual EXPLAIN ANALYZE run — never
    fabricated or estimated."""

    __tablename__ = "benchmarks"

    recommendation_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("optimization_recommendations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    kind: Mapped[str] = mapped_column(String(32), nullable=False)  # "index" | "rewrite"

    applied_sql: Mapped[str | None] = mapped_column(Text, nullable=True)
    rollback_sql: Mapped[str | None] = mapped_column(Text, nullable=True)

    before_execution_time_ms: Mapped[float | None] = mapped_column(Float, nullable=True)
    after_execution_time_ms: Mapped[float | None] = mapped_column(Float, nullable=True)
    before_plan_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    after_plan_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    improvement_pct: Mapped[float | None] = mapped_column(Float, nullable=True)

    approved_by_user_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=True)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    recommendation: Mapped["OptimizationRecommendation"] = relationship(back_populates="benchmarks")
    approved_by: Mapped["User | None"] = relationship()
