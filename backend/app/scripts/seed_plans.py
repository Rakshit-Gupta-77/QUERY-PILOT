"""Idempotently seeds/updates the plan catalog. Safe to run on every deploy.

Business numbers below (limits, pricing) are the initial configuration referenced
in the product spec; change them here (or in the admin dashboard once built) —
never hard-code plan limits elsewhere in the app.
"""
import asyncio

import structlog

from app.core.asyncio_windows import apply_windows_event_loop_policy

apply_windows_event_loop_policy()

from app.core.config import settings  # noqa: E402

from app.core.database import AsyncSessionLocal  # noqa: E402 -- must follow the policy call above
from app.models.plan import Plan  # noqa: E402
from app.repositories.plan_repository import PlanRepository  # noqa: E402

logger = structlog.get_logger(__name__)

PLAN_DEFINITIONS = [
    dict(
        key="trial",
        name="Free Trial",
        price_cents=0,
        database_limit=2,
        analysis_limit=100,
        ai_optimization_limit=25,
        history_retention_days=7,
        team_member_limit=3,
        private_agent_available=False,
        features={"github_integration": True, "slack_integration": True, "api_access": False, "audit_logs": False},
    ),
    dict(
        key="pro",
        name="Pro",
        price_cents=1900,
        stripe_price_id=settings.stripe_price_pro or None,
        database_limit=5,
        analysis_limit=1000,
        ai_optimization_limit=200,
        history_retention_days=30,
        team_member_limit=3,
        private_agent_available=False,
        features={"github_integration": True, "slack_integration": True, "api_access": True, "audit_logs": False},
    ),
    dict(
        key="team",
        name="Team",
        price_cents=7900,
        stripe_price_id=settings.stripe_price_team or None,
        database_limit=15,
        analysis_limit=5000,
        ai_optimization_limit=1000,
        history_retention_days=90,
        team_member_limit=10,
        private_agent_available=False,
        features={"github_integration": True, "slack_integration": True, "api_access": True, "audit_logs": True},
    ),
    dict(
        key="business",
        name="Business",
        price_cents=24900,
        stripe_price_id=settings.stripe_price_business or None,
        database_limit=50,
        analysis_limit=20000,
        ai_optimization_limit=5000,
        history_retention_days=180,
        team_member_limit=30,
        private_agent_available=True,
        features={"github_integration": True, "slack_integration": True, "api_access": True, "audit_logs": True},
    ),
    dict(
        key="enterprise",
        name="Enterprise",
        price_cents=0,
        database_limit=999_999,
        analysis_limit=999_999,
        ai_optimization_limit=999_999,
        history_retention_days=365,
        team_member_limit=999_999,
        private_agent_available=True,
        features={
            "github_integration": True,
            "slack_integration": True,
            "api_access": True,
            "audit_logs": True,
            "sso_ready": True,
        },
    ),
]


async def seed_plans() -> None:
    async with AsyncSessionLocal() as db:
        repo = PlanRepository(db)
        for definition in PLAN_DEFINITIONS:
            existing = await repo.get_by_key(definition["key"])
            if existing:
                for field, value in definition.items():
                    setattr(existing, field, value)
                logger.info("plan.updated", key=definition["key"])
            else:
                db.add(Plan(**definition))
                logger.info("plan.created", key=definition["key"])
        await db.commit()


if __name__ == "__main__":
    asyncio.run(seed_plans())
