"""Runs PostgreSQL EXPLAIN against a customer database (spec section 19).

Only a plain SELECT (SqlSafetyClass.SAFE_READ) is ever explained with ANALYZE
(which executes the query). Anything else — INSERT/UPDATE/DELETE, or a SELECT
wrapping a data-modifying CTE — gets a plan-only EXPLAIN, which PostgreSQL
never executes regardless of statement type. DDL/DROP/TRUNCATE is refused
outright since there's no meaningful query plan to show."""

from dataclasses import dataclass

from app.models.database_connection import DatabaseConnection
from app.services import customer_db, sql_intelligence
from app.services.sql_intelligence import SqlSafetyClass, SqlParseError

EXPLAIN_STATEMENT_TIMEOUT_MS = 15_000


class UnsafeToExplainError(ValueError):
    pass


@dataclass
class ExplainResult:
    plan: dict
    executed: bool
    safety_class: SqlSafetyClass
    planning_time_ms: float | None
    execution_time_ms: float | None


async def explain_query(connection: DatabaseConnection, password: str, sql: str) -> ExplainResult:
    try:
        parsed = sql_intelligence.parse(sql)
    except SqlParseError as exc:
        raise UnsafeToExplainError(str(exc)) from exc

    safety = sql_intelligence.classify_safety(parsed)
    if safety == SqlSafetyClass.DESTRUCTIVE:
        raise UnsafeToExplainError(
            "This looks like a DDL or unfiltered-delete statement — there's no query plan to analyze, "
            "and QueryPilot won't run it."
        )

    executed = safety == SqlSafetyClass.SAFE_READ
    options = "ANALYZE, BUFFERS, FORMAT JSON" if executed else "FORMAT JSON"
    explain_sql = f"EXPLAIN ({options}) {sql}"

    aconn = await customer_db.connect(connection, password, statement_timeout_ms=EXPLAIN_STATEMENT_TIMEOUT_MS)
    try:
        async with aconn.cursor() as cur:
            await cur.execute(explain_sql)
            (rows,) = await cur.fetchone()
    finally:
        await aconn.close()

    root = rows[0]
    return ExplainResult(
        plan=root["Plan"],
        executed=executed,
        safety_class=safety,
        planning_time_ms=root.get("Planning Time"),
        execution_time_ms=root.get("Execution Time"),
    )
