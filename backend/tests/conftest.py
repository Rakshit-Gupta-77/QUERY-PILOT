import os
from collections.abc import AsyncGenerator
from unittest.mock import AsyncMock, patch

import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.asyncio_windows import apply_windows_event_loop_policy

apply_windows_event_loop_policy()

# Local dev (see README) publishes Postgres on host port 5442 to avoid clashing
# with a native install; CI (see .github/workflows/ci.yml) runs Postgres on the
# standard 5432 via a service container, so this is overridable.
TEST_DATABASE_ADMIN_URL = os.environ.get(
    "TEST_DATABASE_ADMIN_URL", "postgresql://querypilot:querypilot@localhost:5442/querypilot"
)
TEST_DATABASE_URL = os.environ.get(
    "TEST_DATABASE_URL", "postgresql+psycopg://querypilot:querypilot@localhost:5442/querypilot_test"
)


def _target_db_credentials() -> dict:
    """Connection details for a real, reachable Postgres to use as the stand-in
    'customer database' in database-connection tests — the same server (and
    database) our own test engine manages, parsed from TEST_DATABASE_ADMIN_URL
    so this works both locally (port 5442) and in CI (port 5432)."""
    import psycopg

    info = psycopg.conninfo.conninfo_to_dict(TEST_DATABASE_ADMIN_URL)
    return {
        "host": info.get("host", "localhost"),
        "port": int(info.get("port", 5432)),
        "username": info["user"],
        "password": info["password"],
    }


def _ensure_test_database() -> None:
    import psycopg

    admin_conn = psycopg.connect(TEST_DATABASE_ADMIN_URL, autocommit=True)
    try:
        exists = admin_conn.execute("SELECT 1 FROM pg_database WHERE datname = 'querypilot_test'").fetchone()
        if not exists:
            admin_conn.execute("CREATE DATABASE querypilot_test")
    finally:
        admin_conn.close()

    # querypilot_test doubles as the "customer database" in database-connection
    # and query-intelligence tests, which need pg_stat_statements installed.
    test_db_params = psycopg.conninfo.conninfo_to_dict(TEST_DATABASE_ADMIN_URL) | {"dbname": "querypilot_test"}
    test_db_conn = psycopg.connect(**test_db_params, autocommit=True)
    try:
        test_db_conn.execute("CREATE EXTENSION IF NOT EXISTS pg_stat_statements")
    except psycopg.Error:
        pass  # shared_preload_libraries not configured on this Postgres — stats tests will skip themselves
    finally:
        test_db_conn.close()


@pytest_asyncio.fixture
async def engine() -> AsyncGenerator:
    # Function-scoped so it always binds to the current test's event loop
    # (pytest-asyncio gives each test its own loop by default on Windows).
    _ensure_test_database()
    import app.models  # noqa: F401 -- registers all models on Base.metadata
    from app.core.database import Base

    test_engine = create_async_engine(TEST_DATABASE_URL, future=True)
    async with test_engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
    yield test_engine
    await test_engine.dispose()


@pytest_asyncio.fixture
async def db_session(engine) -> AsyncGenerator[AsyncSession, None]:
    session_factory = async_sessionmaker(bind=engine, expire_on_commit=False, autoflush=False)
    async with session_factory() as session:
        yield session


@pytest_asyncio.fixture
def target_db_credentials(engine) -> dict:
    """Depends on `engine` so the target database (querypilot_test) is
    guaranteed to exist and have our schema before a test connects to it."""
    return _target_db_credentials()


@pytest_asyncio.fixture
async def seeded_plans(db_session: AsyncSession):
    from app.models.plan import Plan
    from app.scripts.seed_plans import PLAN_DEFINITIONS

    for definition in PLAN_DEFINITIONS:
        db_session.add(Plan(**definition))
    await db_session.commit()


def _override_get_db_for(engine):
    session_factory = async_sessionmaker(bind=engine, expire_on_commit=False, autoflush=False)

    async def _override():
        async with session_factory() as session:
            yield session

    return _override


@pytest_asyncio.fixture
async def client(engine, seeded_plans) -> AsyncGenerator[AsyncClient, None]:
    """HTTP client for functional tests. Rate limiting is stubbed out here since
    it depends on real Redis and is exercised separately in test_rate_limit.py —
    mixing it into every auth/workspace test would make those tests about Redis
    connection handling instead of the business logic they're meant to verify."""
    from app.core.database import get_db
    from app.main import app

    app.dependency_overrides[get_db] = _override_get_db_for(engine)
    transport = ASGITransport(app=app)
    with patch("app.api.v1.endpoints.auth.enforce_rate_limit", new=AsyncMock(return_value=None)):
        async with AsyncClient(transport=transport, base_url="http://test") as ac:
            yield ac
    app.dependency_overrides.clear()


@pytest_asyncio.fixture
async def client_with_real_rate_limiting(engine, seeded_plans) -> AsyncGenerator[AsyncClient, None]:
    import app.core.rate_limit as rate_limit_module
    from app.core.database import get_db
    from app.main import app

    app.dependency_overrides[get_db] = _override_get_db_for(engine)
    # The cached client (if any) belongs to a previous test's now-closed event
    # loop — force a fresh one bound to this test's loop.
    rate_limit_module._redis = None
    redis = rate_limit_module.get_redis()
    await redis.flushdb()
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac
    app.dependency_overrides.clear()
