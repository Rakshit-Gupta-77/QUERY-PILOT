"""Thin wrapper around the Stripe SDK (spec: Stripe Checkout, Customer Portal,
webhook signature verification). Every call sets `stripe.api_key` from current
settings right before use rather than once at import time, so tests can patch
`settings.stripe_secret_key` without needing to reload this module.

All Stripe I/O goes through the SDK's `_async` methods (verified present on
the pinned `stripe==11.4.1` release via introspection) so this integrates
cleanly with the rest of the async FastAPI app."""

import uuid

import stripe

from app.core.config import settings
from app.models.plan import Plan


class BillingNotConfiguredError(Exception):
    """Raised when a Stripe operation is attempted without STRIPE_SECRET_KEY
    (or STRIPE_WEBHOOK_SECRET for webhook verification) configured."""


class BillingError(Exception):
    """Wraps a Stripe API error into a message safe to show a user."""


def _require_configured() -> None:
    if not settings.stripe_secret_key:
        raise BillingNotConfiguredError("Billing is not configured for this deployment.")
    stripe.api_key = settings.stripe_secret_key


async def create_checkout_session(
    *,
    workspace_id: uuid.UUID,
    plan: Plan,
    existing_stripe_customer_id: str | None,
    customer_email: str,
    success_url: str,
    cancel_url: str,
) -> str:
    _require_configured()
    if not plan.stripe_price_id:
        raise BillingError(f"The {plan.name} plan has no Stripe price configured yet.")

    params: dict = {
        "mode": "subscription",
        "line_items": [{"price": plan.stripe_price_id, "quantity": 1}],
        "success_url": success_url,
        "cancel_url": cancel_url,
        "client_reference_id": str(workspace_id),
        "metadata": {"workspace_id": str(workspace_id), "plan_key": plan.key},
        "subscription_data": {"metadata": {"workspace_id": str(workspace_id), "plan_key": plan.key}},
    }
    if existing_stripe_customer_id:
        params["customer"] = existing_stripe_customer_id
    else:
        params["customer_email"] = customer_email

    try:
        session = await stripe.checkout.Session.create_async(**params)
    except stripe.error.StripeError as exc:
        raise BillingError(str(exc.user_message or exc)) from exc
    if not session.url:
        raise BillingError("Stripe did not return a checkout URL.")
    return session.url


async def create_portal_session(*, stripe_customer_id: str, return_url: str) -> str:
    _require_configured()
    try:
        session = await stripe.billing_portal.Session.create_async(
            customer=stripe_customer_id, return_url=return_url
        )
    except stripe.error.StripeError as exc:
        raise BillingError(str(exc.user_message or exc)) from exc
    return session.url


async def retrieve_subscription(stripe_subscription_id: str) -> stripe.Subscription:
    _require_configured()
    return await stripe.Subscription.retrieve_async(stripe_subscription_id)


async def list_invoices(*, stripe_customer_id: str, limit: int = 12) -> list[dict]:
    _require_configured()
    result = await stripe.Invoice.list_async(customer=stripe_customer_id, limit=limit)
    return [
        {
            "id": invoice.id,
            "amount_paid_cents": invoice.amount_paid,
            "currency": invoice.currency,
            "status": invoice.status,
            "created_at": invoice.created,
            "hosted_invoice_url": invoice.hosted_invoice_url,
        }
        for invoice in result.data
    ]


def construct_webhook_event(*, payload: bytes, signature_header: str) -> stripe.Event:
    if not settings.stripe_webhook_secret:
        raise BillingNotConfiguredError("Stripe webhook secret is not configured.")
    return stripe.Webhook.construct_event(payload, signature_header, settings.stripe_webhook_secret)
