"""SQL parsing helpers built on SQLGlot (spec section 21). Used to fingerprint
queries, classify their safety before execution, and pull structural facts
(e.g. SELECT *) that feed the rule engine. No regex-only parsing — real AST."""

import enum
import hashlib

import sqlglot
from sqlglot import exp

DIALECT = "postgres"


class SqlSafetyClass(str, enum.Enum):
    SAFE_READ = "SAFE_READ"
    MUTATING = "MUTATING"
    DESTRUCTIVE = "DESTRUCTIVE"
    UNKNOWN = "UNKNOWN"


_DESTRUCTIVE_TYPES = (exp.Drop, exp.TruncateTable, exp.Alter)


class SqlParseError(ValueError):
    pass


def parse(sql: str) -> exp.Expression:
    try:
        return sqlglot.parse_one(sql, dialect=DIALECT)
    except Exception as exc:  # noqa: BLE001 -- sqlglot raises its own error types
        raise SqlParseError(f"Could not parse SQL: {exc}") from exc


def classify_safety(parsed: exp.Expression) -> SqlSafetyClass:
    if isinstance(parsed, _DESTRUCTIVE_TYPES):
        return SqlSafetyClass.DESTRUCTIVE
    if isinstance(parsed, exp.Delete) and parsed.args.get("where") is None:
        return SqlSafetyClass.DESTRUCTIVE
    if isinstance(parsed, (exp.Insert, exp.Update, exp.Delete)):
        return SqlSafetyClass.MUTATING
    if isinstance(parsed, exp.Select):
        # A SELECT can still contain a data-modifying CTE, e.g. `WITH x AS (DELETE ... RETURNING *) SELECT * FROM x`.
        for cte in parsed.find_all(exp.CTE):
            if isinstance(cte.this, (exp.Insert, exp.Update, exp.Delete)):
                return SqlSafetyClass.MUTATING
        return SqlSafetyClass.SAFE_READ
    return SqlSafetyClass.UNKNOWN


def fingerprint_sql(sql: str) -> str:
    """Normalizes a query so that `WHERE id = 10` and `WHERE id = 20` collapse
    to the same fingerprint, per spec section 17/31."""
    parsed = parse(sql)

    def _mask_literals(node: exp.Expression) -> exp.Expression:
        if isinstance(node, (exp.Literal, exp.Boolean, exp.Null)):
            return exp.Placeholder()
        return node

    normalized = parsed.transform(_mask_literals)
    return normalized.sql(dialect=DIALECT, normalize=True)


def fingerprint_hash(fingerprint: str) -> str:
    return hashlib.sha256(fingerprint.encode()).hexdigest()


def has_select_star(parsed: exp.Expression) -> bool:
    if not isinstance(parsed, exp.Select):
        return False
    return any(isinstance(e, exp.Star) for e in parsed.expressions)


def referenced_tables(parsed: exp.Expression) -> list[str]:
    return sorted({table.name for table in parsed.find_all(exp.Table) if table.name})
