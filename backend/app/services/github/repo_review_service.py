"""Static (no execution) SQL review over a customer's GitHub repository —
spec: "analyze SQL/database code, generate optimization suggestions", "never
auto-modify/push code". There is no live database connection here, so this
reuses the same SQLGlot-based parsing/safety-classification used elsewhere
(app.services.sql_intelligence) but never runs EXPLAIN or anything else
against a real database — findings are derived purely from the SQL text."""

from dataclasses import dataclass, field

import sqlglot

from app.services import sql_intelligence
from app.services.ai import llm_client
from app.services.ai.llm_client import AIServiceUnavailableError
from app.services.github import app_client

_RELEVANT_PATH_HINTS = ("migrations/", "alembic/versions/", "db/migrate/")
MAX_FILES = 20
MAX_FILE_BYTES = 200_000


def is_relevant_path(path: str) -> bool:
    lower = path.lower()
    if lower.endswith(".sql"):
        return True
    return any(hint in lower for hint in _RELEVANT_PATH_HINTS)


@dataclass
class StaticFinding:
    statement_index: int
    safety_class: str
    select_star: bool
    snippet: str


@dataclass
class FileReview:
    path: str
    findings: list[StaticFinding] = field(default_factory=list)
    ai_summary: str | None = None
    ai_suggestions: list[str] = field(default_factory=list)


def analyze_sql_text(text: str) -> list[StaticFinding]:
    """Parses every statement in a SQL file independently — one bad statement
    (e.g. a dialect-specific snippet SQLGlot can't parse) doesn't sink the
    whole file's review."""
    try:
        statements = sqlglot.parse(text, dialect=sql_intelligence.DIALECT)
    except Exception:  # noqa: BLE001 -- SQLGlot raises its own error hierarchy
        return []

    findings: list[StaticFinding] = []
    for index, statement in enumerate(statements):
        if statement is None:
            continue
        try:
            safety = sql_intelligence.classify_safety(statement)
            select_star = sql_intelligence.has_select_star(statement)
        except Exception:  # noqa: BLE001
            continue
        is_notable = safety in (sql_intelligence.SqlSafetyClass.DESTRUCTIVE, sql_intelligence.SqlSafetyClass.MUTATING)
        if is_notable or select_star:
            findings.append(
                StaticFinding(
                    statement_index=index,
                    safety_class=safety.value,
                    select_star=select_star,
                    snippet=statement.sql(dialect=sql_intelligence.DIALECT)[:300],
                )
            )
    return findings


async def discover_sql_files(installation_token: str, *, owner: str, repo: str, ref: str) -> list[str]:
    tree = await app_client.get_repo_tree(installation_token, owner=owner, repo=repo, ref=ref)
    candidates = [entry["path"] for entry in tree if entry.get("type") == "blob" and is_relevant_path(entry["path"])]
    return candidates[:MAX_FILES]


async def review_repository(installation_token: str, *, owner: str, repo: str, ref: str) -> list[FileReview]:
    paths = await discover_sql_files(installation_token, owner=owner, repo=repo, ref=ref)
    reviews: list[FileReview] = []

    for path in paths:
        content = await app_client.get_file_content(installation_token, owner=owner, repo=repo, path=path)
        if len(content.encode("utf-8")) > MAX_FILE_BYTES:
            content = content[:MAX_FILE_BYTES]

        findings = analyze_sql_text(content)
        if not findings:
            continue

        review = FileReview(path=path, findings=findings)
        try:
            result = await llm_client.get_code_review_suggestion(
                path=path, sql_text=content, findings=[f.__dict__ for f in findings]
            )
            review.ai_summary = result.recommendation.summary
            review.ai_suggestions = result.recommendation.suggestions
        except AIServiceUnavailableError:
            pass  # static findings still stand on their own; AI is a bonus, not a requirement

        reviews.append(review)

    return reviews
