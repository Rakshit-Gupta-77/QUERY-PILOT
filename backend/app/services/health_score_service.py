"""Database health score, 0-100 (spec section 32). Every number here is
computed from data QueryPilot actually collected — discovered schema,
pg_stat_statements snapshots, rule-engine findings, detected regressions.
No category is ever a placeholder; a category with no data yet returns a
neutral 100 with an explanation saying so, rather than a fabricated number."""

import uuid
from dataclasses import dataclass, field

from app.models.query_intelligence import QueryAnalysis
from app.repositories.database_connection_repository import DatabaseConnectionRepository
from app.repositories.monitoring_repository import MonitoringRepository
from app.repositories.query_intelligence_repository import QueryIntelligenceRepository

LARGE_TABLE_ROW_THRESHOLD = 10_000
REGRESSION_PENALTY = {"CRITICAL": 30, "HIGH": 15, "MEDIUM": 5}


@dataclass
class CategoryScore:
    score: int
    explanation: str


@dataclass
class HealthScore:
    overall: int
    categories: dict[str, CategoryScore] = field(default_factory=dict)


def _query_performance(regressions) -> CategoryScore:
    if not regressions:
        return CategoryScore(100, "No unresolved performance regressions detected.")
    penalty = sum(REGRESSION_PENALTY.get(r.severity, 5) for r in regressions)
    score = max(0, 100 - penalty)
    return CategoryScore(
        score, f"{len(regressions)} unresolved regression(s) detected across recent query stat collections."
    )


def _index_efficiency(tables) -> CategoryScore:
    if not tables:
        return CategoryScore(100, "No schema discovered yet — connect and discover a database to score this.")
    large_tables = [t for t in tables if (t.approximate_row_count or 0) >= LARGE_TABLE_ROW_THRESHOLD]
    if not large_tables:
        return CategoryScore(100, "No large tables discovered yet that would need dedicated indexes.")
    under_indexed = [t for t in large_tables if not any(not i.is_primary for i in t.indexes)]
    score = round(100 * (1 - len(under_indexed) / len(large_tables)))
    if under_indexed:
        names = ", ".join(t.table_name for t in under_indexed[:3])
        return CategoryScore(score, f"{len(under_indexed)} of {len(large_tables)} large table(s) have no non-PK index (e.g. {names}).")
    return CategoryScore(score, f"All {len(large_tables)} large table(s) discovered have at least one index.")


def _resource_usage(stat_rows) -> CategoryScore:
    total_hit = sum(m.shared_blks_hit for _f, m in stat_rows if m is not None)
    total_read = sum(m.shared_blks_read for _f, m in stat_rows if m is not None)
    total = total_hit + total_read
    if total == 0:
        return CategoryScore(100, "No buffer statistics collected yet — run 'Collect stats' to score this.")
    ratio = total_hit / total
    return CategoryScore(round(ratio * 100), f"Shared buffer cache hit ratio is {ratio * 100:.1f}% across collected queries.")


def _plan_stability(analyses: list[QueryAnalysis]) -> CategoryScore:
    if not analyses:
        return CategoryScore(100, "No query analyses yet — analyze a query to score this.")
    mismatches = sum(1 for a in analyses if any(f.get("rule_id") == "row_estimate_mismatch" for f in a.findings_json))
    score = round(100 * (1 - mismatches / len(analyses)))
    return CategoryScore(
        score, f"{mismatches} of the last {len(analyses)} analyzed quer{'y has' if mismatches == 1 else 'ies have'} planner row-estimate mismatches."
    )


def _query_reliability(analyses: list[QueryAnalysis]) -> CategoryScore:
    if not analyses:
        return CategoryScore(100, "No query analyses yet — analyze a query to score this.")
    clean = sum(1 for a in analyses if not a.findings_json)
    score = round(100 * clean / len(analyses))
    return CategoryScore(score, f"{clean} of the last {len(analyses)} analyzed queries had zero rule-engine findings.")


async def compute_health_score(db, *, workspace_id: uuid.UUID, connection_id: uuid.UUID) -> HealthScore:
    connection = await DatabaseConnectionRepository(db).get_with_schema(
        workspace_id=workspace_id, connection_id=connection_id
    )
    tables = connection.tables if connection else []

    monitoring_repo = MonitoringRepository(db)
    regressions = await monitoring_repo.list_regressions(connection_id, include_resolved=False)

    qi_repo = QueryIntelligenceRepository(db)
    stat_rows = await qi_repo.list_fingerprints_with_latest_metric(connection_id)
    analyses = await qi_repo.list_analyses(connection_id, limit=20)

    categories = {
        "query_performance": _query_performance(regressions),
        "index_efficiency": _index_efficiency(tables),
        "resource_usage": _resource_usage(stat_rows),
        "plan_stability": _plan_stability(analyses),
        "query_reliability": _query_reliability(analyses),
    }
    overall = round(sum(c.score for c in categories.values()) / len(categories))
    return HealthScore(overall=overall, categories=categories)
