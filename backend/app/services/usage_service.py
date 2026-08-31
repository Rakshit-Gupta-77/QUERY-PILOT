from datetime import datetime

from fastapi import HTTPException, status

from app.models.enums import SubscriptionStatus
from app.models.subscription import Subscription


def assert_subscription_usable(subscription: Subscription | None) -> None:
    """Blocks database analysis features once a workspace's trial/subscription
    has lapsed. Per spec section 10: data stays readable, but analysis stops."""
    if subscription is None:
        raise HTTPException(status_code=status.HTTP_402_PAYMENT_REQUIRED, detail="This workspace has no active subscription")
    if subscription.status in (SubscriptionStatus.EXPIRED, SubscriptionStatus.CANCELED):
        raise HTTPException(
            status_code=status.HTTP_402_PAYMENT_REQUIRED,
            detail="Your trial or subscription has ended. Upgrade to keep analyzing databases.",
        )


def usage_period_start(subscription: Subscription) -> datetime:
    """Start of the window plan usage limits (analyses, AI optimizations) are
    counted against. Trials count from when the trial started; paid
    subscriptions count from the current Stripe billing period start (set by
    the billing webhook). Falls back to the subscription row's own creation
    time if neither is set yet (e.g. a paid subscription whose first webhook
    hasn't landed)."""
    if subscription.status == SubscriptionStatus.TRIALING and subscription.trial_started_at:
        return subscription.trial_started_at
    return subscription.current_period_start or subscription.created_at


def assert_can_add_database(subscription: Subscription, current_count: int) -> None:
    assert_subscription_usable(subscription)
    if current_count >= subscription.plan.database_limit:
        raise HTTPException(
            status_code=status.HTTP_402_PAYMENT_REQUIRED,
            detail=(
                f"Your {subscription.plan.name} plan allows up to "
                f"{subscription.plan.database_limit} connected database(s). Upgrade to connect more."
            ),
        )


def assert_can_analyze_query(subscription: Subscription, current_count: int) -> None:
    assert_subscription_usable(subscription)
    if current_count >= subscription.plan.analysis_limit:
        raise HTTPException(
            status_code=status.HTTP_402_PAYMENT_REQUIRED,
            detail=(
                f"Your {subscription.plan.name} plan allows up to "
                f"{subscription.plan.analysis_limit} query analyses per billing period. Upgrade for more."
            ),
        )


def assert_can_generate_ai_recommendation(subscription: Subscription, current_count: int) -> None:
    assert_subscription_usable(subscription)
    if current_count >= subscription.plan.ai_optimization_limit:
        raise HTTPException(
            status_code=status.HTTP_402_PAYMENT_REQUIRED,
            detail=(
                f"Your {subscription.plan.name} plan allows up to "
                f"{subscription.plan.ai_optimization_limit} AI optimizations per billing period. Upgrade for more."
            ),
        )
