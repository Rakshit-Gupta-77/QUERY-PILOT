"""Structured AI output schema (spec section 24). Gemini is forced to respond
in exactly this shape via `response_schema=`, so there is never any prose to
parse — a response either validates against this or the call fails cleanly."""

from pydantic import BaseModel, Field


class IndexRecommendation(BaseModel):
    table: str
    columns: list[str]
    create_index_sql: str = Field(description="A single CREATE INDEX statement. Nothing else.")
    rationale: str


class AIRecommendation(BaseModel):
    summary: str
    root_causes: list[str]
    recommendations: list[str]
    optimized_sql: str | None = Field(
        default=None, description="A rewritten SELECT with equivalent results, or null if no rewrite helps."
    )
    index_recommendations: list[IndexRecommendation] = Field(default_factory=list)
    tradeoffs: list[str] = Field(default_factory=list)
    risks: list[str] = Field(default_factory=list)
    confidence: float = Field(ge=0.0, le=1.0)
    requires_benchmark: bool


class CodeReviewSuggestion(BaseModel):
    summary: str
    suggestions: list[str] = Field(default_factory=list)
    risk_notes: list[str] = Field(default_factory=list)
