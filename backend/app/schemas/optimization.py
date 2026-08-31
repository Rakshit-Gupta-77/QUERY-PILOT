import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict


class IndexRecommendationResponse(BaseModel):
    table: str
    columns: list[str]
    create_index_sql: str
    rationale: str


class RecommendationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    analysis_id: uuid.UUID
    summary: str
    root_causes: list[str]
    recommendations: list[str]
    optimized_sql: str | None
    index_recommendations: list[IndexRecommendationResponse]
    tradeoffs: list[str]
    risks: list[str]
    confidence: float
    requires_benchmark: bool
    model: str
    input_tokens: int
    output_tokens: int
    estimated_cost_usd: float
    created_at: datetime


class ApplyIndexRequest(BaseModel):
    create_index_sql: str
    approved: bool = False


class BenchmarkRewriteRequest(BaseModel):
    optimized_sql: str


class BenchmarkResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    kind: str
    applied_sql: str | None
    rollback_sql: str | None
    before_execution_time_ms: float | None
    after_execution_time_ms: float | None
    improvement_pct: float | None
    before_plan_json: dict | None
    after_plan_json: dict | None
    created_at: datetime
