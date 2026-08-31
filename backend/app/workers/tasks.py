from datetime import datetime, timezone

import structlog
from sqlalchemy import select

from app.core.database import AsyncSessionLocal
from app.models.enums import SubscriptionStatus
from app.models.subscription import Subscription

logger = structlog.get_logger(__name__)


async def expire_trials(ctx) -> int:
    """Marks TRIALING subscriptions whose trial_ends_at has passed as EXPIRED.
    Runs on a schedule so trial gating (see subscription_service) reflects reality
    even if nobody hits the API for that workspace."""
    async with AsyncSessionLocal() as db:
        now = datetime.now(timezone.utc)
        result = await db.execute(
            select(Subscription).where(
                Subscription.status == SubscriptionStatus.TRIALING,
                Subscription.trial_ends_at.is_not(None),
                Subscription.trial_ends_at < now,
            )
        )
        subscriptions = list(result.scalars().all())
        for sub in subscriptions:
            sub.status = SubscriptionStatus.EXPIRED
        await db.commit()
        if subscriptions:
            logger.info("trials.expired", count=len(subscriptions))
        return len(subscriptions)
