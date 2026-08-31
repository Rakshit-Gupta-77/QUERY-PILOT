"""Deterministic rule engine (spec section 20). Runs BEFORE any AI involvement —
these findings are facts derived from the actual execution plan, not guesses.
Each rule walks the EXPLAIN plan tree and/or the parsed SQL AST."""

import re
from dataclasses import asdict, dataclass, field

from sqlglot import exp

from app.services import sql_intelligence

LARGE_TABLE_ROW_THRESHOLD = 10_000
ROW_ESTIMATE_MISMATCH_RATIO = 10.0
EXPENSIVE_TIME_MS = 100.0
EXPENSIVE_LOOP_COUNT = 50


@dataclass
class Finding:
    rule_id: str
    title: str
    severity: str  # LOW | MEDIUM | HIGH | CRITICAL
    evidence: dict = field(default_factory=dict)
    explanation: str = ""
    recommendation: str = ""
    confidence: float = 1.0

    def to_dict(self) -> dict:
        return asdict(self)


def _rows_of(node: dict) -> float:
    return node.get("Actual Rows", node.get("Plan Rows", 0)) or 0


def _rows_scanned(node: dict) -> float:
    """How many rows the scan actually had to read, not how many it returned —
    a highly selective filter can still mean a full-table scan underneath."""
    returned = node.get("Actual Rows", node.get("Plan Rows", 0)) or 0
    removed = node.get("Rows Removed by Filter", 0) or 0
    loops = node.get("Actual Loops", 1) or 1
    return (returned + removed) * loops


def _walk(node: dict):
    yield node
    for child in node.get("Plans", []):
        yield from _walk(child)


def _rule_seq_scan_large_table(node: dict) -> Finding | None:
    if node.get("Node Type") != "Seq Scan":
        return None
    rows = _rows_scanned(node)
    if rows < LARGE_TABLE_ROW_THRESHOLD:
        return None
    relation = node.get("Relation Name", "unknown table")
    return Finding(
        rule_id="seq_scan_large_table",
        title="Sequential scan on a large table",
        severity="HIGH",
        evidence={"relation": relation, "rows_scanned": rows, "rows_returned": _rows_of(node), "filter": node.get("Filter")},
        explanation=(
            f"PostgreSQL is scanning roughly {int(rows):,} rows of '{relation}' instead of using an index"
            + (f", filtering on: {node['Filter']}" if node.get("Filter") else ".")
        ),
        recommendation=(
            f"Consider adding an index on the column(s) used in the filter for '{relation}'."
            if node.get("Filter")
            else f"Consider whether '{relation}' needs an index for this access pattern."
        ),
        confidence=0.9,
    )


def _rule_bad_row_estimate(node: dict) -> Finding | None:
    if "Actual Rows" not in node or "Plan Rows" not in node:
        return None
    plan_rows = node["Plan Rows"] or 0
    actual_rows = node["Actual Rows"] or 0
    if plan_rows == 0 and actual_rows == 0:
        return None
    ratio = (max(plan_rows, actual_rows) + 1) / (min(plan_rows, actual_rows) + 1)
    if ratio < ROW_ESTIMATE_MISMATCH_RATIO:
        return None
    return Finding(
        rule_id="row_estimate_mismatch",
        title="Planner row estimate is far off from reality",
        severity="MEDIUM",
        evidence={"node_type": node.get("Node Type"), "estimated_rows": plan_rows, "actual_rows": actual_rows},
        explanation=(
            f"The planner estimated {int(plan_rows):,} rows for this "
            f"{node.get('Node Type', 'step')} but {int(actual_rows):,} rows actually came out — "
            "a mismatch this large often leads PostgreSQL to pick the wrong plan."
        ),
        recommendation="Run ANALYZE on the underlying table(s) to refresh planner statistics.",
        confidence=0.7,
    )


def _rule_expensive_sort(node: dict) -> Finding | None:
    if node.get("Node Type") != "Sort":
        return None
    time_ms = node.get("Actual Total Time")
    disk_sort = node.get("Sort Space Type") == "Disk"
    if not disk_sort and (time_ms is None or time_ms < EXPENSIVE_TIME_MS):
        return None
    return Finding(
        rule_id="expensive_sort",
        title="Expensive sort" + (" spilling to disk" if disk_sort else ""),
        severity="HIGH" if disk_sort else "MEDIUM",
        evidence={"sort_key": node.get("Sort Key"), "actual_total_time_ms": time_ms, "sort_space_type": node.get("Sort Space Type")},
        explanation=(
            f"Sorting by {node.get('Sort Key')} took {time_ms:.1f}ms"
            + (" and spilled to disk (work_mem was too small to sort in memory)." if disk_sort else ".")
        ),
        recommendation=(
            f"Consider an index covering {node.get('Sort Key')} so PostgreSQL can avoid this sort entirely."
        ),
        confidence=0.8,
    )


def _rule_expensive_nested_loop(node: dict) -> Finding | None:
    if node.get("Node Type") != "Nested Loop":
        return None
    loops = node.get("Actual Loops", 1) or 1
    time_ms = node.get("Actual Total Time")
    if loops < EXPENSIVE_LOOP_COUNT or time_ms is None or time_ms < EXPENSIVE_TIME_MS:
        return None
    return Finding(
        rule_id="expensive_nested_loop",
        title="Expensive nested loop join",
        severity="HIGH",
        evidence={"loops": loops, "actual_total_time_ms": time_ms},
        explanation=(
            f"This nested loop join ran its inner side {loops:,} times, "
            f"taking {time_ms:.1f}ms total — nested loops scale poorly as the outer row count grows."
        ),
        recommendation="Consider an index on the join column(s), or check whether a hash/merge join would be cheaper.",
        confidence=0.65,
    )


def _rule_function_blocks_index(node: dict) -> Finding | None:
    if node.get("Node Type") != "Seq Scan":
        return None
    filter_text = node.get("Filter") or ""
    match = re.search(r"\b(lower|upper|date|date_trunc|extract|coalesce|cast)\s*\(", filter_text, re.IGNORECASE)
    if not match:
        return None
    return Finding(
        rule_id="function_prevents_index_usage",
        title="Function on a filtered column prevents index usage",
        severity="MEDIUM",
        evidence={"relation": node.get("Relation Name"), "filter": filter_text},
        explanation=(
            f"The filter `{filter_text}` wraps a column in {match.group(1)}(...), which stops PostgreSQL "
            "from using a plain b-tree index on that column."
        ),
        recommendation=f"Consider an expression index matching the {match.group(1)}(...) expression used in the filter.",
        confidence=0.55,
    )


_PLAN_RULES = [
    _rule_seq_scan_large_table,
    _rule_bad_row_estimate,
    _rule_expensive_sort,
    _rule_expensive_nested_loop,
    _rule_function_blocks_index,
]


def _rule_select_star(parsed: exp.Expression) -> Finding | None:
    if not sql_intelligence.has_select_star(parsed):
        return None
    return Finding(
        rule_id="select_star",
        title="Avoid SELECT *",
        severity="LOW",
        explanation="Selecting every column pulls more data than most callers need and defeats covering indexes.",
        recommendation="List only the columns this query actually uses.",
        confidence=1.0,
    )


def evaluate(plan_root: dict, parsed_sql: exp.Expression) -> list[Finding]:
    findings: list[Finding] = []

    for node in _walk(plan_root):
        for rule in _PLAN_RULES:
            finding = rule(node)
            if finding is not None:
                findings.append(finding)

    star_finding = _rule_select_star(parsed_sql)
    if star_finding is not None:
        findings.append(star_finding)

    severity_order = {"CRITICAL": 0, "HIGH": 1, "MEDIUM": 2, "LOW": 3}
    findings.sort(key=lambda f: severity_order.get(f.severity, 99))
    return findings
