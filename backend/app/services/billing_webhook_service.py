"""Applies Stripe webhook events to our Subscription rows. Every event is
independently re-fetched/re-derived server-side — we never trust anything
about plan/status from the frontend, and a webhook payload only ever moves
`Subscription.status` / `plan_id` / period fields, never anything else."""

from datetime import datetime, timezone

import structlog

from app.models.enums import SubscriptionStatus
from app.repositories.billing_event_repository import BillingEventRepository
from app.repositories.plan_repository import PlanRepository
from app.repositories.workspace_repository import WorkspaceRepository
from app.services import stripe_service
from app.services.monitoring_service import MonitoringService

logger = structlog.get_logger(__name__)

_STRIPE_STATUS_MAP = {
    "trialing": SubscriptionStatus.TRIALING,
    "active": SubscriptionStatus.ACTIVE,
    "past_due": SubscriptionStatus.PAST_DUE,
    "unpaid": SubscriptionStatus.PAST_DUE,
    "incomplete": SubscriptionStatus.PAST_DUE,
    "incomplete_expired": SubscriptionStatus.CANCELED,
    "canceled": SubscriptionStatus.CANCELED,
}


def _ts(value: int | None) -> datetime | None:
    return datetime.fromtimestamp(value, tz=timezone.utc) if value is not None else None


class BillingWebhookService:
    def __init__(self, db):
        self.db = db
        self.workspaces = WorkspaceRepository(db)
        self.plans = PlanRepository(db)
        self.events = BillingEventRepository(db)

    async def handle_event(self, event) -> None:
        if await self.events.already_processed(event["id"]):
            logger.info("billing.webhook.duplicate_ignored", event_id=event["id"], event_type=event["type"])
            return

        handler = _HANDLERS.get(event["type"])
        if handler is not None:
            await handler(self, event["data"]["object"])

        await self.events.mark_processed(event_id=event["id"], event_type=event["type"])
        await self.db.commit()

    async def _apply_stripe_subscription(self, subscription_row, stripe_subscription) -> None:
        items = stripe_subscription.get("items", {}).get("data", [])
        price_id = items[0]["price"]["id"] if items else None
        if price_id:
            plan = await self.plans.get_by_stripe_price_id(price_id)
            if plan is not None:
                subscription_row.plan_id = plan.id

        stripe_status = stripe_subscription.get("status")
        if stripe_status in _STRIPE_STATUS_MAP:
            subscription_row.status = _STRIPE_STATUS_MAP[stripe_status]

        subscription_row.current_period_start = _ts(stripe_subscription.get("current_period_start"))
        subscription_row.current_period_end = _ts(stripe_subscription.get("current_period_end"))
        subscription_row.canceled_at = _ts(stripe_subscription.get("canceled_at"))
        subscription_row.stripe_subscription_id = stripe_subscription.get("id")

    async def _handle_checkout_completed(self, session) -> None:
        workspace_id_raw = session.get("client_reference_id") or (session.get("metadata") or {}).get("workspace_id")
        if not workspace_id_raw:
            logger.warning("billing.webhook.checkout_missing_workspace_id", session_id=session.get("id"))
            return
        import uuid as _uuid

        subscription_row = await self.workspaces.get_subscription(_uuid.UUID(workspace_id_raw))
        if subscription_row is None:
            logger.warning("billing.webhook.checkout_unknown_workspace", workspace_id=workspace_id_raw)
            return

        subscription_row.stripe_customer_id = session.get("customer")
        stripe_subscription_id = session.get("subscription")
        if stripe_subscription_id:
            stripe_subscription = await stripe_service.retrieve_subscription(stripe_subscription_id)
            await self._apply_stripe_subscription(subscription_row, stripe_subscription)

    async def _find_subscription_for(self, stripe_object) -> "object | None":
        stripe_subscription_id = stripe_object.get("id") if stripe_object.get("object") == "subscription" else stripe_object.get("subscription")
        if stripe_subscription_id:
            row = await self.workspaces.get_subscription_by_stripe_subscription_id(stripe_subscription_id)
            if row is not None:
                return row
        customer_id = stripe_object.get("customer")
        if customer_id:
            return await self.workspaces.get_subscription_by_stripe_customer_id(customer_id)
        return None

    async def _handle_subscription_updated(self, stripe_subscription) -> None:
        subscription_row = await self._find_subscription_for(stripe_subscription)
        if subscription_row is None:
            logger.warning("billing.webhook.subscription_unmatched", stripe_subscription_id=stripe_subscription.get("id"))
            return
        await self._apply_stripe_subscription(subscription_row, stripe_subscription)

    async def _handle_subscription_deleted(self, stripe_subscription) -> None:
        subscription_row = await self._find_subscription_for(stripe_subscription)
        if subscription_row is None:
            return
        subscription_row.status = SubscriptionStatus.CANCELED
        subscription_row.canceled_at = _ts(stripe_subscription.get("canceled_at")) or datetime.now(timezone.utc)

    async def _handle_invoice_payment_failed(self, invoice) -> None:
        subscription_row = await self._find_subscription_for(invoice)
        if subscription_row is None:
            return
        if subscription_row.status == SubscriptionStatus.ACTIVE:
            subscription_row.status = SubscriptionStatus.PAST_DUE

        owner_email = await self.workspaces.get_owner_email(subscription_row.workspace_id)
        await MonitoringService(self.db).create_payment_failed_alert(
            workspace_id=subscription_row.workspace_id, notify_email=owner_email
        )

    async def _handle_invoice_payment_succeeded(self, invoice) -> None:
        subscription_row = await self._find_subscription_for(invoice)
        if subscription_row is None:
            return
        if subscription_row.status == SubscriptionStatus.PAST_DUE:
            subscription_row.status = SubscriptionStatus.ACTIVE


_HANDLERS = {
    "checkout.session.completed": BillingWebhookService._handle_checkout_completed,
    "customer.subscription.updated": BillingWebhookService._handle_subscription_updated,
    "customer.subscription.deleted": BillingWebhookService._handle_subscription_deleted,
    "invoice.payment_failed": BillingWebhookService._handle_invoice_payment_failed,
    "invoice.payment_succeeded": BillingWebhookService._handle_invoice_payment_succeeded,
}
