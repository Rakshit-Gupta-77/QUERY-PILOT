import uuid

import stripe
import structlog
from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, get_workspace_membership, require_role
from app.core.config import settings
from app.core.database import get_db
from app.models.enums import WorkspaceRole
from app.models.user import User
from app.models.workspace import WorkspaceMember
from app.repositories.database_connection_repository import DatabaseConnectionRepository
from app.repositories.optimization_repository import OptimizationRepository
from app.repositories.plan_repository import PlanRepository
from app.repositories.query_intelligence_repository import QueryIntelligenceRepository
from app.repositories.workspace_repository import WorkspaceRepository
from app.schemas.billing import (
    BillingOverviewResponse,
    CheckoutSessionResponse,
    CreateCheckoutSessionRequest,
    InvoiceResponse,
    PortalSessionResponse,
    UsageResponse,
)
from app.schemas.workspace import PlanResponse, SubscriptionResponse
from app.services import stripe_service
from app.services.billing_webhook_service import BillingWebhookService
from app.services.stripe_service import BillingError, BillingNotConfiguredError
from app.services.usage_service import usage_period_start

logger = structlog.get_logger(__name__)

router = APIRouter(prefix="/workspaces/{workspace_id}/billing", tags=["billing"])
webhook_router = APIRouter(prefix="/billing", tags=["billing"])


async def _get_subscription_or_404(workspace_id: uuid.UUID, db: AsyncSession):
    subscription = await WorkspaceRepository(db).get_subscription(workspace_id)
    if subscription is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="This workspace has no subscription")
    return subscription


@router.get("", response_model=BillingOverviewResponse)
async def get_billing_overview(
    workspace_id: uuid.UUID,
    membership: WorkspaceMember = Depends(get_workspace_membership),
    db: AsyncSession = Depends(get_db),
):
    subscription = await _get_subscription_or_404(workspace_id, db)
    since = usage_period_start(subscription)

    databases_used = await DatabaseConnectionRepository(db).count_for_workspace(workspace_id)
    analyses_used = await QueryIntelligenceRepository(db).count_analyses_since(workspace_id=workspace_id, since=since)
    ai_used = await OptimizationRepository(db).count_recommendations_since(workspace_id=workspace_id, since=since)
    available_plans = await PlanRepository(db).list_active()

    return BillingOverviewResponse(
        subscription=SubscriptionResponse.model_validate(subscription, from_attributes=True),
        usage=UsageResponse(
            databases_used=databases_used,
            databases_limit=subscription.plan.database_limit,
            analyses_used=analyses_used,
            analyses_limit=subscription.plan.analysis_limit,
            ai_optimizations_used=ai_used,
            ai_optimizations_limit=subscription.plan.ai_optimization_limit,
        ),
        available_plans=[PlanResponse.model_validate(p, from_attributes=True) for p in available_plans],
        billing_configured=bool(settings.stripe_secret_key),
        has_stripe_customer=bool(subscription.stripe_customer_id),
    )


@router.post("/checkout", response_model=CheckoutSessionResponse)
async def create_checkout_session(
    workspace_id: uuid.UUID,
    payload: CreateCheckoutSessionRequest,
    membership: WorkspaceMember = Depends(require_role(WorkspaceRole.OWNER)),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    subscription = await _get_subscription_or_404(workspace_id, db)
    if subscription.stripe_subscription_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="This workspace already has a paid subscription. Use the billing portal to change plans.",
        )

    plan = await PlanRepository(db).get_by_key(payload.plan_key)
    if plan is None or not plan.is_active or not plan.stripe_price_id:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Unknown or unavailable plan")

    try:
        checkout_url = await stripe_service.create_checkout_session(
            workspace_id=workspace_id,
            plan=plan,
            existing_stripe_customer_id=subscription.stripe_customer_id,
            customer_email=user.email,
            success_url=f"{settings.frontend_url}/dashboard/billing?checkout=success",
            cancel_url=f"{settings.frontend_url}/dashboard/billing?checkout=canceled",
        )
    except BillingNotConfiguredError as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc
    except BillingError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    return CheckoutSessionResponse(checkout_url=checkout_url)


@router.post("/portal", response_model=PortalSessionResponse)
async def create_portal_session(
    workspace_id: uuid.UUID,
    membership: WorkspaceMember = Depends(require_role(WorkspaceRole.OWNER)),
    db: AsyncSession = Depends(get_db),
):
    subscription = await _get_subscription_or_404(workspace_id, db)
    if not subscription.stripe_customer_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Subscribe to a paid plan before managing billing.",
        )

    try:
        portal_url = await stripe_service.create_portal_session(
            stripe_customer_id=subscription.stripe_customer_id,
            return_url=f"{settings.frontend_url}/dashboard/billing",
        )
    except BillingNotConfiguredError as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc
    except BillingError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    return PortalSessionResponse(portal_url=portal_url)


@router.get("/invoices", response_model=list[InvoiceResponse])
async def list_invoices(
    workspace_id: uuid.UUID,
    membership: WorkspaceMember = Depends(require_role(WorkspaceRole.OWNER)),
    db: AsyncSession = Depends(get_db),
):
    subscription = await _get_subscription_or_404(workspace_id, db)
    if not subscription.stripe_customer_id:
        return []

    try:
        invoices = await stripe_service.list_invoices(stripe_customer_id=subscription.stripe_customer_id)
    except BillingNotConfiguredError as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc
    except BillingError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc

    return [InvoiceResponse.model_validate(invoice) for invoice in invoices]


@webhook_router.post("/webhook", status_code=status.HTTP_200_OK)
async def stripe_webhook(request: Request, db: AsyncSession = Depends(get_db)):
    payload = await request.body()
    signature_header = request.headers.get("stripe-signature", "")

    try:
        event = stripe_service.construct_webhook_event(payload=payload, signature_header=signature_header)
    except BillingNotConfiguredError as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc
    except stripe.error.SignatureVerificationError as exc:
        logger.warning("billing.webhook.invalid_signature")
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid Stripe signature") from exc

    await BillingWebhookService(db).handle_event(event)
    return {"received": True}
