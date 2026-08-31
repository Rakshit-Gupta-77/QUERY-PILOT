"""Collects query statistics from pg_stat_statements (spec section 17).

Targets PostgreSQL 13+, where pg_stat_statements exposes total_exec_time /
mean_exec_time (renamed from total_time / mean_time in PG 13). Older servers
aren't supported yet — see README limitations.
"""

from dataclasses import dataclass

from app.models.database_connection import DatabaseConnection
from app.services import customer_db, sql_intelligence
from app.services.sql_intelligence import SqlParseError

TOP_N_QUERIES = 100

_STATS_QUERY = """
    SELECT query, calls, total_exec_time, mean_exec_time, min_exec_time, max_exec_time,
           rows, shared_blks_hit, shared_blks_read
    FROM pg_stat_statements
    WHERE dbid = (SELECT oid FROM pg_database WHERE datname = current_database())
      AND query NOT ILIKE 'EXPLAIN%%'
    ORDER BY total_exec_time DESC
    LIMIT %(limit)s
"""


@dataclass
class CollectedQueryStat:
    fingerprint: str
    fingerprint_hash: str
    sample_query: str
    calls: int
    total_exec_time_ms: float
    mean_exec_time_ms: float
    min_exec_time_ms: float
    max_exec_time_ms: float
    rows: int
    shared_blks_hit: int
    shared_blks_read: int


async def collect_query_stats(connection: DatabaseConnection, password: str) -> list[CollectedQueryStat]:
    aconn = await customer_db.connect(connection, password)
    try:
        async with aconn.cursor() as cur:
            await cur.execute(_STATS_QUERY, {"limit": TOP_N_QUERIES})
            rows = await cur.fetchall()
    finally:
        await aconn.close()

    results: list[CollectedQueryStat] = []
    for query_text, calls, total_time, mean_time, min_time, max_time, row_count, blks_hit, blks_read in rows:
        try:
            fingerprint = sql_intelligence.fingerprint_sql(query_text)
        except SqlParseError:
            # pg_stat_statements can contain fragments (e.g. from PL/pgSQL) that
            # don't parse as standalone SQL — skip rather than fail the whole batch.
            continue
        results.append(
            CollectedQueryStat(
                fingerprint=fingerprint,
                fingerprint_hash=sql_intelligence.fingerprint_hash(fingerprint),
                sample_query=query_text,
                calls=calls,
                total_exec_time_ms=total_time,
                mean_exec_time_ms=mean_time,
                min_exec_time_ms=min_time,
                max_exec_time_ms=max_time,
                rows=row_count,
                shared_blks_hit=blks_hit,
                shared_blks_read=blks_read,
            )
        )
    return results
