"""Client for an OpenAI-compatible LLM endpoint.

The default endpoint is local Ollama, so QueryPilot does not require a hosted
AI API. The provider remains replaceable through configuration and the
structured Pydantic schemas are still validated before results are returned.
"""

import json
from dataclasses import dataclass

import httpx
import structlog

from app.core.config import settings
from app.services.ai.schemas import AIRecommendation, CodeReviewSuggestion

logger = structlog.get_logger(__name__)

REQUEST_TIMEOUT_SECONDS = 30.0


class AIServiceUnavailableError(RuntimeError):
    pass


@dataclass
class AIRecommendationResult:
    recommendation: AIRecommendation | CodeReviewSuggestion
    model: str
    input_tokens: int
    output_tokens: int
    estimated_cost_usd: float


SYSTEM_PROMPT = """You are a senior PostgreSQL database performance engineer working inside QueryPilot.

You will be given deterministic evidence collected from a customer's database. Never invent facts beyond that
evidence. You recommend; you never execute anything yourself. Return only valid JSON matching the requested
schema. Every create_index_sql must be one complete CREATE INDEX statement, optimized_sql must be a read-only
SELECT, and requires_benchmark must be true for unverified performance claims."""


CODE_REVIEW_SYSTEM_PROMPT = """You are a senior database engineer reviewing SQL found in a customer's repository.
Use only the supplied SQL and deterministic static findings. Never claim runtime performance without an execution
plan. Return only valid JSON matching the requested schema and never suggest modifying the repository automatically."""


def _schema_instruction(response_schema: type) -> str:
    return (
        "Your response must be JSON matching this JSON Schema exactly:\n"
        f"{json.dumps(response_schema.model_json_schema(), indent=2)}"
    )


def _estimate_cost(input_tokens: int, output_tokens: int) -> float:
    # Local models have no metered provider cost.
    return 0.0


async def _generate_structured(*, system_prompt: str, user_content: str, response_schema: type):
    url = f"{settings.llm_base_url.rstrip('/')}/chat/completions"
    payload = {
        "model": settings.llm_model,
        "messages": [
            {"role": "system", "content": f"{system_prompt}\n\n{_schema_instruction(response_schema)}"},
            {"role": "user", "content": user_content},
        ],
        "temperature": 0,
        "response_format": {"type": "json_object"},
    }
    headers = {"Content-Type": "application/json"}
    if settings.llm_api_key:
        headers["Authorization"] = f"Bearer {settings.llm_api_key}"

    try:
        async with httpx.AsyncClient(timeout=REQUEST_TIMEOUT_SECONDS) as client:
            response = await client.post(url, json=payload, headers=headers)
            response.raise_for_status()
            body = response.json()
    except httpx.TimeoutException as exc:
        raise AIServiceUnavailableError("The LLM took too long to respond. Try again shortly.") from exc
    except httpx.HTTPStatusError as exc:
        if exc.response.status_code in (401, 403):
            raise AIServiceUnavailableError("LLM authentication failed.") from exc
        if exc.response.status_code == 429:
            raise AIServiceUnavailableError("LLM is rate-limited right now. Try again shortly.") from exc
        raise AIServiceUnavailableError(f"LLM rejected the request ({exc.response.status_code}).") from exc
    except (httpx.HTTPError, ValueError) as exc:
        logger.error("llm.request.failed", error_type=type(exc).__name__, error=str(exc))
        raise AIServiceUnavailableError("Could not reach the configured LLM.") from exc

    try:
        content = body["choices"][0]["message"]["content"]
        parsed = response_schema.model_validate_json(content)
    except (KeyError, IndexError, TypeError, ValueError) as exc:
        raise AIServiceUnavailableError("The LLM did not return usable structured JSON.") from exc

    usage = body.get("usage") or {}
    input_tokens = int(usage.get("prompt_tokens") or 0)
    output_tokens = int(usage.get("completion_tokens") or 0)
    return parsed, input_tokens, output_tokens


async def get_recommendation(evidence: dict) -> AIRecommendationResult:
    parsed, input_tokens, output_tokens = await _generate_structured(
        system_prompt=SYSTEM_PROMPT,
        user_content=(
            "Analyze this query and produce a structured recommendation. Evidence (JSON):\n\n"
            f"{json.dumps(evidence, indent=2, default=str)}"
        ),
        response_schema=AIRecommendation,
    )
    return AIRecommendationResult(
        recommendation=parsed,
        model=settings.llm_model,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        estimated_cost_usd=_estimate_cost(input_tokens, output_tokens),
    )


async def get_code_review_suggestion(*, path: str, sql_text: str, findings: list[dict]) -> AIRecommendationResult:
    parsed, input_tokens, output_tokens = await _generate_structured(
        system_prompt=CODE_REVIEW_SYSTEM_PROMPT,
        user_content=(
            f"File: {path}\n\nStatic findings (JSON):\n{json.dumps(findings, indent=2, default=str)}\n\n"
            f"SQL text:\n{sql_text[:8000]}"
        ),
        response_schema=CodeReviewSuggestion,
    )
    return AIRecommendationResult(
        recommendation=parsed,
        model=settings.llm_model,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        estimated_cost_usd=_estimate_cost(input_tokens, output_tokens),
    )
