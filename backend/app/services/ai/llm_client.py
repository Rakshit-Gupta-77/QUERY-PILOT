"""Thin wrapper around the Google Gen AI SDK (Gemini) — spec section 22/75.

One call, one structured response — no autonomous multi-turn agent loop.
Evidence is gathered deterministically beforehand (see evidence.py) and
handed to the model in full; it never executes anything or calls back into
our systems."""

import json
from dataclasses import dataclass

import httpx
import structlog
from google import genai
from google.genai import errors, types

from app.core.config import settings
from app.services.ai.schemas import AIRecommendation, CodeReviewSuggestion

logger = structlog.get_logger(__name__)

MODEL = settings.gemini_model

# Bounds how long one recommendation request can take. The SDK's own default
# (up to 5 attempts, backoff up to 60s each) can otherwise leave an HTTP
# request hanging for minutes before it ever reaches our own error handling.
REQUEST_TIMEOUT_MS = 30_000
_HTTP_OPTIONS = types.HttpOptions(
    timeout=REQUEST_TIMEOUT_MS,
    retry_options=types.HttpRetryOptions(attempts=2, initial_delay=1.0, max_delay=5.0),
)

# Google AI (Gemini Developer API) pricing, USD per token, standard tier, prompts <= 200k tokens.
# gemini-3.7-flash intro pricing runs through 2026-12-31 (then $1.50 / $7.50 per 1M) — recheck before then.
_PRICING_PER_TOKEN = {
    "gemini-2.5-flash": {"input": 0.30 / 1_000_000, "output": 2.50 / 1_000_000},
    "gemini-3.7-flash": {"input": 0.75 / 1_000_000, "output": 3.75 / 1_000_000},
    "gemini-3.5-flash": {"input": 1.50 / 1_000_000, "output": 9.00 / 1_000_000},
    "gemini-3.1-pro-preview": {"input": 2.00 / 1_000_000, "output": 12.00 / 1_000_000},
}

SYSTEM_PROMPT = """You are a senior PostgreSQL database performance engineer working inside QueryPilot, \
an AI database performance product.

You will be given a SQL query, its real PostgreSQL execution plan, deterministic rule-engine findings that \
already ran against that plan, the schema (tables/columns/indexes/foreign keys) for the tables involved, and \
historical performance data if available. All of this evidence is real, collected from the customer's actual \
database — never invent facts beyond what is given.

You are an assistant, not an autonomous DBA. You recommend; you never execute anything yourself. A human must \
approve any schema change (e.g. creating an index) before it happens, and your suggestions will be validated \
and benchmarked before anyone trusts them. Because of that:
- Every `create_index_sql` you propose must be a single, complete `CREATE INDEX ...` statement — nothing else.
- `optimized_sql` must be a rewritten SELECT that returns equivalent results — never a mutation.
- Be honest about tradeoffs and risks (e.g. write overhead from a new index, whether a rewrite changes semantics).
- Set `confidence` based on how sure you actually are, and set `requires_benchmark` to true whenever a claim \
about performance improvement should be verified against real numbers rather than trusted on your say-so.
"""


class AIServiceUnavailableError(RuntimeError):
    pass


@dataclass
class AIRecommendationResult:
    recommendation: AIRecommendation | CodeReviewSuggestion
    model: str
    input_tokens: int
    output_tokens: int
    estimated_cost_usd: float


def _estimate_cost(model: str, input_tokens: int, output_tokens: int) -> float:
    rates = _PRICING_PER_TOKEN.get(model)
    if rates is None:
        return 0.0
    return input_tokens * rates["input"] + output_tokens * rates["output"]


async def _generate_structured(*, system_prompt: str, user_content: str, response_schema: type):
    if not settings.gemini_api_key:
        raise AIServiceUnavailableError("AI features are not configured on this server (missing GEMINI_API_KEY).")

    client = genai.Client(api_key=settings.gemini_api_key, http_options=_HTTP_OPTIONS)

    try:
        response = await client.aio.models.generate_content(
            model=MODEL,
            contents=user_content,
            config=types.GenerateContentConfig(
                system_instruction=system_prompt,
                response_mime_type="application/json",
                response_schema=response_schema,
            ),
        )
    except httpx.TimeoutException as exc:
        raise AIServiceUnavailableError("The AI service took too long to respond. Try again shortly.") from exc
    except errors.ClientError as exc:
        if exc.code in (401, 403):
            raise AIServiceUnavailableError("AI service authentication failed.") from exc
        if exc.code == 429:
            raise AIServiceUnavailableError("AI service is rate-limited right now. Try again shortly.") from exc
        raise AIServiceUnavailableError(f"AI service rejected the request ({exc.code}).") from exc
    except errors.ServerError as exc:
        raise AIServiceUnavailableError(f"AI service error ({exc.code}).") from exc
    except Exception as exc:  # noqa: BLE001 -- network/transport failures aren't typed SDK errors
        logger.error("ai.generate_content.unexpected_error", error_type=type(exc).__name__, error=str(exc))
        raise AIServiceUnavailableError("Could not reach the AI service.") from exc

    parsed = response.parsed
    if parsed is None or not isinstance(parsed, response_schema):
        raise AIServiceUnavailableError("The AI service did not return a usable response.")

    usage = response.usage_metadata
    input_tokens = (usage.prompt_token_count if usage else None) or 0
    output_tokens = (usage.candidates_token_count if usage else None) or 0
    return parsed, input_tokens, output_tokens


async def get_recommendation(evidence: dict) -> AIRecommendationResult:
    user_content = (
        "Analyze this query and produce a structured recommendation. Evidence (JSON):\n\n"
        f"{json.dumps(evidence, indent=2, default=str)}"
    )
    parsed, input_tokens, output_tokens = await _generate_structured(
        system_prompt=SYSTEM_PROMPT, user_content=user_content, response_schema=AIRecommendation
    )
    return AIRecommendationResult(
        recommendation=parsed,
        model=MODEL,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        estimated_cost_usd=_estimate_cost(MODEL, input_tokens, output_tokens),
    )


CODE_REVIEW_SYSTEM_PROMPT = """You are a senior database engineer reviewing SQL found in a customer's GitHub \
repository (raw .sql files and migration scripts) for QueryPilot, an AI database performance product.

You are given the file's SQL text and deterministic static findings (safety classification per statement, \
whether any SELECT * was found) that already ran against it — no execution plan or live database is available \
for this code, so never claim to know actual runtime performance; only comment on what is knowable from the \
text itself (missing WHERE clauses on mutations, SELECT *, obviously risky DDL). You are an assistant, not an \
autonomous DBA — you only ever produce a read-only summary and suggestions; nothing you say is applied to the \
repository automatically."""


async def get_code_review_suggestion(*, path: str, sql_text: str, findings: list[dict]) -> AIRecommendationResult:
    user_content = (
        f"File: {path}\n\nStatic findings (JSON):\n{json.dumps(findings, indent=2, default=str)}\n\n"
        f"SQL text:\n{sql_text[:8000]}"
    )
    parsed, input_tokens, output_tokens = await _generate_structured(
        system_prompt=CODE_REVIEW_SYSTEM_PROMPT, user_content=user_content, response_schema=CodeReviewSuggestion
    )
    return AIRecommendationResult(
        recommendation=parsed,
        model=MODEL,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        estimated_cost_usd=_estimate_cost(MODEL, input_tokens, output_tokens),
    )
