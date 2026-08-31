import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class AnalyzeQueryRequest(BaseModel):
    sql: str = Field(min_length=1, max_length=20_000)


class FindingResponse(BaseModel):
    rule_id: str
    title: str
    severity: str
    evidence: dict
    explanation: str
    recommendation: str
    confidence: float


class QueryAnalysisResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    raw_sql: str
    fingerprint_text: str
    safety_class: str
    executed: bool
    plan_json: dict
    findings_json: list[FindingResponse]
    planning_time_ms: float | None
    execution_time_ms: float | None
    created_at: datetime


class QueryStatResponse(BaseModel):
    fingerprint_hash: str
    fingerprint_text: str
    sample_query: str
    calls: int
    total_exec_time_ms: float
    mean_exec_time_ms: float
    min_exec_time_ms: float
    max_exec_time_ms: float
    rows: int
    shared_blks_hit: int
    shared_blks_read: int
    collected_at: datetime


class CollectStatsResponse(BaseModel):
    collected_count: int
