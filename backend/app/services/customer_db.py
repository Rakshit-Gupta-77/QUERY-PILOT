"""Shared helper for opening a short-lived connection to a customer's
PostgreSQL database. Used by discovery_service (schema introspection) and
execution_plan_service (EXPLAIN). Never used to read customer row data —
callers are responsible for only running safe, read-only or planning-only SQL."""

import psycopg

from app.models.database_connection import DatabaseConnection

CONNECT_TIMEOUT_SECONDS = 5
DEFAULT_STATEMENT_TIMEOUT_MS = 10_000


def build_conninfo(connection: DatabaseConnection, password: str) -> str:
    return psycopg.conninfo.make_conninfo(
        host=connection.host,
        port=connection.port,
        dbname=connection.database_name,
        user=connection.username,
        password=password,
        sslmode=connection.ssl_mode.value,
    )


def format_connection_error(exc: Exception) -> str:
    """Translate a driver exception into a message safe to show a customer —
    never leak raw stack traces (spec section 55)."""
    message = str(exc).lower()
    if "password authentication failed" in message or "authentication failed" in message:
        return "Invalid username or password."
    if "does not exist" in message and "database" in message:
        return "That database name does not exist on this server."
    if "timeout expired" in message or "timed out" in message:
        return "Connection timed out. Check the host, port, and that this server can reach it."
    if "could not translate host name" in message or "could not connect to server" in message or "connection refused" in message:
        return "Could not reach the database at that host and port."
    if "ssl" in message:
        return "SSL negotiation failed. Check the SSL mode and that the server supports it."
    return "Could not connect to the database. Check your connection details."


async def connect(
    connection: DatabaseConnection, password: str, *, statement_timeout_ms: int = DEFAULT_STATEMENT_TIMEOUT_MS
) -> psycopg.AsyncConnection:
    conninfo = build_conninfo(connection, password)
    aconn = await psycopg.AsyncConnection.connect(conninfo, connect_timeout=CONNECT_TIMEOUT_SECONDS, autocommit=True)
    # Postgres's SET command doesn't accept a bind parameter the way DML/SELECT
    # does, so this has to be a literal — the explicit int() (on top of the
    # int type hint) is defense-in-depth against a future caller passing
    # something else through; statement_timeout_ms is never derived from
    # request input at any call site today.
    await aconn.execute(f"SET statement_timeout = {int(statement_timeout_ms)}")
    return aconn
