"""Connects to a customer's PostgreSQL database to test connectivity and
discover schema metadata (tables/columns/indexes/foreign keys). Every query
here is read-only against system catalogs (information_schema / pg_catalog) —
this module never executes user-supplied SQL and never reads customer row
data. See spec sections 13, 14, 16, 54."""

import uuid
from dataclasses import dataclass

from app.models.database_connection import (
    DatabaseConnection,
    DiscoveredColumn,
    DiscoveredForeignKey,
    DiscoveredIndex,
    DiscoveredTable,
)
from app.services.customer_db import connect as _connect
from app.services.customer_db import format_connection_error

_EXCLUDED_SCHEMAS = ["pg_catalog", "information_schema", "pg_toast"]


@dataclass
class TestConnectionResult:
    success: bool
    postgres_version: str | None = None
    pg_stat_statements_available: bool = False
    error: str | None = None


async def test_connection(connection: DatabaseConnection, password: str) -> TestConnectionResult:
    try:
        aconn = await _connect(connection, password)
    except Exception as exc:  # noqa: BLE001 -- driver raises many exception types; all become a friendly message
        return TestConnectionResult(success=False, error=format_connection_error(exc))

    try:
        async with aconn.cursor() as cur:
            await cur.execute("SELECT version()")
            (version,) = await cur.fetchone()

            await cur.execute("SELECT EXISTS (SELECT 1 FROM pg_extension WHERE extname = 'pg_stat_statements')")
            (pg_stat_statements_available,) = await cur.fetchone()

        return TestConnectionResult(
            success=True, postgres_version=version, pg_stat_statements_available=pg_stat_statements_available
        )
    except Exception as exc:  # noqa: BLE001
        return TestConnectionResult(success=False, error=format_connection_error(exc))
    finally:
        await aconn.close()


_TABLES_QUERY = """
    SELECT n.nspname AS schema_name, c.relname AS table_name, c.reltuples::bigint AS approx_rows
    FROM pg_class c
    JOIN pg_namespace n ON n.oid = c.relnamespace
    WHERE c.relkind = 'r' AND NOT (n.nspname = ANY(%(excluded)s))
    ORDER BY n.nspname, c.relname
"""

_PRIMARY_KEYS_QUERY = """
    SELECT tc.table_schema, tc.table_name, kcu.column_name
    FROM information_schema.table_constraints tc
    JOIN information_schema.key_column_usage kcu
      ON tc.constraint_name = kcu.constraint_name AND tc.table_schema = kcu.table_schema
    WHERE tc.constraint_type = 'PRIMARY KEY' AND NOT (tc.table_schema = ANY(%(excluded)s))
"""

_COLUMNS_QUERY = """
    SELECT table_schema, table_name, column_name, data_type, is_nullable, ordinal_position
    FROM information_schema.columns
    WHERE NOT (table_schema = ANY(%(excluded)s))
    ORDER BY table_schema, table_name, ordinal_position
"""

_INDEXES_QUERY = """
    SELECT n.nspname AS schema_name, t.relname AS table_name, i.relname AS index_name,
           pg_get_indexdef(ix.indexrelid) AS index_definition,
           ix.indisunique AS is_unique, ix.indisprimary AS is_primary
    FROM pg_index ix
    JOIN pg_class i ON i.oid = ix.indexrelid
    JOIN pg_class t ON t.oid = ix.indrelid
    JOIN pg_namespace n ON n.oid = t.relnamespace
    WHERE NOT (n.nspname = ANY(%(excluded)s))
    ORDER BY n.nspname, t.relname, i.relname
"""

_FOREIGN_KEYS_QUERY = """
    SELECT tc.table_schema, tc.table_name, kcu.column_name,
           ccu.table_schema AS references_schema, ccu.table_name AS references_table,
           ccu.column_name AS references_column
    FROM information_schema.table_constraints tc
    JOIN information_schema.key_column_usage kcu
      ON tc.constraint_name = kcu.constraint_name AND tc.table_schema = kcu.table_schema
    JOIN information_schema.constraint_column_usage ccu
      ON tc.constraint_name = ccu.constraint_name AND tc.table_schema = ccu.table_schema
    WHERE tc.constraint_type = 'FOREIGN KEY' AND NOT (tc.table_schema = ANY(%(excluded)s))
"""


async def discover_schema(connection: DatabaseConnection, password: str) -> list[DiscoveredTable]:
    """Connects, pulls schema metadata, and returns transient (unpersisted)
    DiscoveredTable ORM objects with connection_id set. Raises on connection
    failure — callers should have already called test_connection()."""
    aconn = await _connect(connection, password)
    try:
        params = {"excluded": _EXCLUDED_SCHEMAS}

        async with aconn.cursor() as cur:
            await cur.execute(_PRIMARY_KEYS_QUERY, params)
            primary_keys = {(row[0], row[1], row[2]) for row in await cur.fetchall()}

            await cur.execute(_TABLES_QUERY, params)
            table_rows = await cur.fetchall()

            await cur.execute(_COLUMNS_QUERY, params)
            column_rows = await cur.fetchall()

            await cur.execute(_INDEXES_QUERY, params)
            index_rows = await cur.fetchall()

            await cur.execute(_FOREIGN_KEYS_QUERY, params)
            fk_rows = await cur.fetchall()
    finally:
        await aconn.close()

    tables: dict[tuple[str, str], DiscoveredTable] = {}
    for schema_name, table_name, approx_rows in table_rows:
        table_id = uuid.uuid4()
        table = DiscoveredTable(
            id=table_id,
            connection_id=connection.id,
            schema_name=schema_name,
            table_name=table_name,
            approximate_row_count=max(approx_rows, 0) if approx_rows is not None else None,
        )
        tables[(schema_name, table_name)] = table

    for schema_name, table_name, column_name, data_type, is_nullable, ordinal_position in column_rows:
        table = tables.get((schema_name, table_name))
        if table is None:
            continue
        table.columns.append(
            DiscoveredColumn(
                table_id=table.id,
                column_name=column_name,
                data_type=data_type,
                is_nullable=(is_nullable == "YES"),
                is_primary_key=(schema_name, table_name, column_name) in primary_keys,
                ordinal_position=ordinal_position,
            )
        )

    for schema_name, table_name, index_name, index_definition, is_unique, is_primary in index_rows:
        table = tables.get((schema_name, table_name))
        if table is None:
            continue
        table.indexes.append(
            DiscoveredIndex(
                table_id=table.id,
                index_name=index_name,
                index_definition=index_definition,
                is_unique=is_unique,
                is_primary=is_primary,
            )
        )

    for schema_name, table_name, column_name, ref_schema, ref_table, ref_column in fk_rows:
        table = tables.get((schema_name, table_name))
        if table is None:
            continue
        table.foreign_keys.append(
            DiscoveredForeignKey(
                table_id=table.id,
                column_name=column_name,
                references_schema=ref_schema,
                references_table=ref_table,
                references_column=ref_column,
            )
        )

    return list(tables.values())
