"""Defense in depth (spec section 25): never trust AI-generated SQL just
because the model was instructed to only produce safe statements. Every
piece of SQL the AI model returns is re-parsed and re-classified independently
before it's shown to a user or ever allowed to run against a real database."""

from sqlglot import exp

from app.services import sql_intelligence
from app.services.ai.schemas import AIRecommendation


def is_create_index_statement(sql: str) -> bool:
    try:
        parsed = sql_intelligence.parse(sql)
    except sql_intelligence.SqlParseError:
        return False
    return isinstance(parsed, exp.Create) and str(parsed.args.get("kind") or "").upper() == "INDEX"


def derive_rollback_sql(create_index_sql: str) -> str | None:
    """Only ever called after is_create_index_statement() has already passed —
    a CREATE INDEX's rollback is deterministic (spec section 29)."""
    try:
        parsed = sql_intelligence.parse(create_index_sql)
    except sql_intelligence.SqlParseError:
        return None
    if not isinstance(parsed, exp.Create) or not isinstance(parsed.this, exp.Index):
        return None
    index_name = parsed.this.this.name
    concurrently = " CONCURRENTLY" if parsed.args.get("concurrently") else ""
    return f"DROP INDEX{concurrently} IF EXISTS {index_name}"


def sanitize_recommendation(recommendation: AIRecommendation) -> AIRecommendation:
    safe_indexes = [idx for idx in recommendation.index_recommendations if is_create_index_statement(idx.create_index_sql)]

    optimized_sql = recommendation.optimized_sql
    if optimized_sql:
        try:
            parsed = sql_intelligence.parse(optimized_sql)
            if sql_intelligence.classify_safety(parsed) != sql_intelligence.SqlSafetyClass.SAFE_READ:
                optimized_sql = None
        except sql_intelligence.SqlParseError:
            optimized_sql = None

    return recommendation.model_copy(update={"index_recommendations": safe_indexes, "optimized_sql": optimized_sql})
