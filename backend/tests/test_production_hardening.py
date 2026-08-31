from unittest.mock import patch

import pytest
from httpx import ASGITransport, AsyncClient
from starlette.applications import Starlette
from starlette.responses import PlainTextResponse
from starlette.routing import Route

from app.core.config import Settings
from app.core.general_rate_limit import GeneralRateLimitMiddleware
from app.core.security_headers import SecurityHeadersMiddleware

def _safe_production_settings() -> Settings:
    return Settings(
        environment="production",
        jwt_secret="a-real-random-production-secret-value",
        encryption_key="zpN1sZTOhpQ6cJKmL0N-Yj29tvXR5v8qFhLQ9r6z6Zg=",
        frontend_url="https://app.querypilot.dev",
        sentry_dsn="https://example@sentry.io/1",
    )


def test_validate_for_production_flags_insecure_defaults():
    # Explicit values, not ambient .env content — this repo's own .env has real
    # secrets set for local dev/testing, so relying on unset fields here would
    # make the test's outcome depend on what happens to be in that file.
    insecure = Settings(
        environment="production",
        jwt_secret="dev-only-insecure-secret",
        encryption_key="",
        frontend_url="http://app.querypilot.dev",
        sentry_dsn="",
    )
    problems = insecure.validate_for_production()
    assert any("JWT_SECRET" in p for p in problems)
    assert any("ENCRYPTION_KEY" in p for p in problems)
    assert any("FRONTEND_URL" in p for p in problems)
    assert any("SENTRY_DSN" in p for p in problems)


def test_validate_for_production_passes_with_safe_config():
    assert _safe_production_settings().validate_for_production() == []


def test_dev_settings_are_not_validated_as_production():
    # is_production is what gates the check in app.main — a dev Settings instance
    # is expected to carry "insecure" defaults; that's fine, they're just not for prod.
    dev = Settings()
    assert dev.is_production is False


@pytest.mark.asyncio
async def test_security_headers_present_on_every_response(client: AsyncClient):
    response = await client.get("/health")
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["x-frame-options"] == "DENY"
    assert response.headers["referrer-policy"] == "strict-origin-when-cross-origin"
    assert "permissions-policy" in response.headers


@pytest.mark.asyncio
async def test_hsts_only_sent_in_production():
    async def endpoint(request):
        return PlainTextResponse("ok")

    app = Starlette(routes=[Route("/", endpoint)])
    app.add_middleware(SecurityHeadersMiddleware)
    transport = ASGITransport(app=app)

    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        with patch("app.core.security_headers.settings.environment", "development"):
            dev_response = await ac.get("/")
        with patch("app.core.security_headers.settings.environment", "production"):
            prod_response = await ac.get("/")

    assert "strict-transport-security" not in dev_response.headers
    assert prod_response.headers["strict-transport-security"] == "max-age=63072000; includeSubDomains"


async def _build_rate_limited_app() -> Starlette:
    async def endpoint(request):
        return PlainTextResponse("ok")

    app = Starlette(routes=[Route("/", endpoint), Route("/health", endpoint)])
    app.add_middleware(GeneralRateLimitMiddleware)
    return app


@pytest.mark.asyncio
async def test_general_rate_limit_blocks_after_threshold():
    import app.core.rate_limit as rate_limit_module

    rate_limit_module._redis = None
    redis = rate_limit_module.get_redis()
    await redis.flushdb()

    app = await _build_rate_limited_app()
    transport = ASGITransport(app=app)

    with patch("app.core.general_rate_limit.settings.api_rate_limit_per_minute", 3):
        async with AsyncClient(transport=transport, base_url="http://test") as ac:
            statuses = [(await ac.get("/")).status_code for _ in range(5)]

    assert statuses[:3] == [200, 200, 200]
    assert statuses[3:] == [429, 429]


@pytest.mark.asyncio
async def test_general_rate_limit_exempts_health_endpoint():
    import app.core.rate_limit as rate_limit_module

    rate_limit_module._redis = None
    redis = rate_limit_module.get_redis()
    await redis.flushdb()

    app = await _build_rate_limited_app()
    transport = ASGITransport(app=app)

    with patch("app.core.general_rate_limit.settings.api_rate_limit_per_minute", 2):
        async with AsyncClient(transport=transport, base_url="http://test") as ac:
            statuses = [(await ac.get("/health")).status_code for _ in range(5)]

    assert statuses == [200, 200, 200, 200, 200]


@pytest.mark.asyncio
async def test_general_rate_limit_fails_open_on_redis_error():
    app = await _build_rate_limited_app()
    transport = ASGITransport(app=app)

    with patch(
        "app.core.general_rate_limit.enforce_rate_limit", side_effect=RuntimeError("redis unreachable")
    ):
        async with AsyncClient(transport=transport, base_url="http://test") as ac:
            response = await ac.get("/")

    assert response.status_code == 200


@pytest.mark.asyncio
async def test_ready_endpoint_reports_healthy_dependencies(client: AsyncClient):
    # A prior test in this file may have bound the module-level Redis client to
    # its own (now-closed) event loop — same reasoning as conftest.py's
    # client_with_real_rate_limiting fixture. Reset it so /ready gets a client
    # bound to this test's loop. Never an issue in real production, which runs
    # one persistent event loop for the process's whole lifetime.
    import app.core.rate_limit as rate_limit_module

    rate_limit_module._redis = None

    response = await client.get("/ready")
    assert response.status_code == 200, response.json()
    assert response.json()["status"] == "ready"


@pytest.mark.asyncio
async def test_ready_endpoint_reports_database_failure(client: AsyncClient):
    from sqlalchemy.ext.asyncio import create_async_engine

    import app.core.rate_limit as rate_limit_module

    rate_limit_module._redis = None  # see comment in the healthy-dependencies test above

    broken_engine = create_async_engine("postgresql+psycopg://nouser:nopass@localhost:1/doesnotexist")
    with patch("app.core.database.engine", broken_engine):
        response = await client.get("/ready")
    await broken_engine.dispose()

    assert response.status_code == 503
    body = response.json()
    assert body["status"] == "not_ready"
    assert any("database" in p for p in body["detail"])


def test_configure_logging_uses_json_renderer_in_production(capsys):
    import structlog

    from app.core.logging_config import configure_logging

    try:
        with patch("app.core.logging_config.settings.environment", "production"):
            configure_logging()
            structlog.get_logger("test").info("hello_prod", key="value")

        out = capsys.readouterr().out.strip()
        assert out.startswith("{")
        assert '"event": "hello_prod"' in out or '"event":"hello_prod"' in out
    finally:
        configure_logging()  # restore ambient (non-production) config for the rest of the suite


def test_configure_logging_uses_console_renderer_outside_production(capsys):
    import structlog

    from app.core.logging_config import configure_logging

    try:
        with patch("app.core.logging_config.settings.environment", "development"):
            configure_logging()
            structlog.get_logger("test").info("hello_dev", key="value")

        out = capsys.readouterr().out.strip()
        assert not out.startswith("{")
        assert "hello_dev" in out
    finally:
        configure_logging()
