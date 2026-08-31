from datetime import datetime

from pydantic import BaseModel, ConfigDict

from app.schemas.workspace import PlanResponse, SubscriptionResponse


class UsageResponse(BaseModel):
    databases_used: int
    databases_limit: int
    analyses_used: int
    analyses_limit: int
    ai_optimizations_used: int
    ai_optimizations_limit: int


class BillingOverviewResponse(BaseModel):
    subscription: SubscriptionResponse
    usage: UsageResponse
    available_plans: list[PlanResponse]
    billing_configured: bool
    has_stripe_customer: bool


class CreateCheckoutSessionRequest(BaseModel):
    plan_key: str


class CheckoutSessionResponse(BaseModel):
    checkout_url: str


class PortalSessionResponse(BaseModel):
    portal_url: str


class InvoiceResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    amount_paid_cents: int
    currency: str
    status: str | None
    created_at: datetime
    hosted_invoice_url: str | None
