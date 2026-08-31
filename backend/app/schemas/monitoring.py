import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict


class RegressionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    fingerprint_id: uuid.UUID
    baseline_mean_ms: float
    current_mean_ms: float
    increase_pct: float
    severity: str
    detected_at: datetime
    resolved: bool


class AlertResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    connection_id: uuid.UUID | None
    alert_type: str
    severity: str
    title: str
    message: str
    is_read: bool
    created_at: datetime


class CategoryScoreResponse(BaseModel):
    score: int
    explanation: str


class HealthScoreResponse(BaseModel):
    overall: int
    categories: dict[str, CategoryScoreResponse]
