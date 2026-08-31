"""Assembles the structured evidence bundle sent to the AI model (spec sections 22/23).

Deliberately reuses data QueryPilot already collected deterministically —
discovered schema (Phase 4) and historical query metrics (Phase 5) — rather
than making the AI call out to the customer database itself. No credentials,
no raw customer row data, ever go into this bundle."""

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.query_intelligence import QueryAnalysis, QueryFingerprint, QueryMetric
from app.repositories.database_connection_repository import DatabaseConnectionRepository
from app.services import sql_intelligence


async def build_schema_context(
    db: AsyncSession, workspace_id: uuid.UUID, connection_id: uuid.UUID, table_names: list[str]
) -> list[dict]:
    connection = await DatabaseConnectionRepository(db).get_with_schema(
        workspace_id=workspace_id, connection_id=connection_id
    )
    if connection is None:
        return []
    wanted = set(table_names)
    context = []
    for table in connection.tables:
        if table.table_name not in wanted:
            continue
        context.append(
            {
                "schema": table.schema_name,
                "table": table.table_name,
                "approximate_row_count": table.approximate_row_count,
                "columns": [
                    {"name": c.column_name, "type": c.data_type, "nullable": c.is_nullable, "primary_key": c.is_primary_key}
                    for c in table.columns
                ],
                "indexes": [
                    {"name": i.index_name, "definition": i.index_definition, "unique": i.is_unique}
                    for i in table.indexes
                ],
                "foreign_keys": [
                    {
                        "column": fk.column_name,
                        "references": f"{fk.references_schema}.{fk.references_table}.{fk.references_column}",
                    }
                    for fk in table.foreign_keys
                ],
            }
        )
    return context


async def build_historical_context(db: AsyncSession, connection_id: uuid.UUID, fingerprint_text: str) -> dict | None:
    fingerprint_hash = sql_intelligence.fingerprint_hash(fingerprint_text)
    result = await db.execute(
        select(QueryFingerprint).where(
            QueryFingerprint.connection_id == connection_id, QueryFingerprint.fingerprint_hash == fingerprint_hash
        )
    )
    fingerprint = result.scalar_one_or_none()
    if fingerprint is None:
        return None

    metrics_result = await db.execute(
        select(QueryMetric)
        .where(QueryMetric.fingerprint_id == fingerprint.id)
        .order_by(QueryMetric.collected_at.desc())
        .limit(5)
    )
    metrics = list(metrics_result.scalars().all())
    if not metrics:
        return None
    return {
        "calls": metrics[0].calls,
        "mean_exec_time_ms": metrics[0].mean_exec_time_ms,
        "total_exec_time_ms": metrics[0].total_exec_time_ms,
        "recent_snapshots": [
            {"collected_at": m.collected_at.isoformat(), "mean_exec_time_ms": m.mean_exec_time_ms, "calls": m.calls}
            for m in metrics
        ],
    }


async def build_evidence_bundle(db: AsyncSession, workspace_id: uuid.UUID, analysis: QueryAnalysis) -> dict:
    parsed = sql_intelligence.parse(analysis.raw_sql)
    table_names = sql_intelligence.referenced_tables(parsed)

    schema_context = await build_schema_context(db, workspace_id, analysis.connection_id, table_names)
    historical_context = await build_historical_context(db, analysis.connection_id, analysis.fingerprint_text)

    return {
        "query": analysis.raw_sql,
        "fingerprint": analysis.fingerprint_text,
        "executed": analysis.executed,
        "safety_class": analysis.safety_class,
        "planning_time_ms": analysis.planning_time_ms,
        "execution_time_ms": analysis.execution_time_ms,
        "execution_plan": analysis.plan_json,
        "rule_engine_findings": analysis.findings_json,
        "schema": schema_context,
        "historical_performance": historical_context,
    }
