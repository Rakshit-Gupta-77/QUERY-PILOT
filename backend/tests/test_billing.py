import hmac
import json
import time
import uuid
from hashlib import sha256
from unittest.mock import AsyncMock, patch

import pytest
from httpx import AsyncClient
from sqlalchemy import select

from app.core.config import settings
from app.models.enums import SubscriptionStatus
from app.models.monitoring import Alert
from app.models.plan import Plan
from app.models.subscription import Subscription

pytestmark = pytest.mark.asyncio

WEBHOOK_SECRET = "whsec_test_secret"


def _sign(payload: bytes, secret: str = WEBHOOK_SECRET, timestamp: int | None = None) -> str:
    timestamp = timestamp if timestamp is not None else int(time.time())
    signed_payload = f"{timestamp}.{payload.decode('utf-8')}"
    signature = hmac.new(secret.encode("utf-8"), signed_payload.encode("utf-8"), sha256).hexdigest()
    return f"t={timestamp},v1={signature}"


def _event_payload(event_id: str, event_type: str, obj: dict) -> bytes:
    return json.dumps({"id": event_id, "type": event_type, "data": {"object": obj}}).encode("utf-8")


async def _signup_and_login(client: AsyncClient, email: str, workspace_name: str) -> tuple[str, str]:
    await client.post(
        "/api/v1/auth/signup",
        json={"email": email, "password": "Sup3rSecret1", "full_name": "Test User", "workspace_name": workspace_name},
    )
    login = await client.post("/api/v1/auth/login", json={"email": email, "password": "Sup3rSecret1"})
    token = login.json()["access_token"]
    workspaces = await client.get("/api/v1/workspaces", headers={"Authorization": f"Bearer {token}"})
    return token, workspaces.json()[0]["id"]


async def _get_subscription(db_session, workspace_id: str) -> Subscription:
    result = await db_session.execute(select(Subscription).where(Subscription.workspace_id == uuid.UUID(workspace_id)))
    return result.scalar_one()


async def _get_plan(db_session, key: str) -> Plan:
    result = await db_session.execute(select(Plan).where(Plan.key == key))
    return result.scalar_one()


async def test_billing_overview_shows_trial_usage_and_limits(client: AsyncClient):
    token, workspace_id = await _signup_and_login(client, "billing1@example.com", "Billing1 Co")

    with patch.object(settings, "stripe_secret_key", ""):
        response = await client.get(f"/api/v1/workspaces/{workspace_id}/billing", headers={"Authorization": f"Bearer {token}"})

    assert response.status_code == 200
    body = response.json()
    assert body["subscription"]["status"] == "TRIALING"
    assert body["subscription"]["plan"]["key"] == "trial"
    assert body["usage"]["databases_used"] == 0
    assert body["usage"]["analyses_used"] == 0
    assert body["usage"]["ai_optimizations_used"] == 0
    assert body["billing_configured"] is False
    assert body["has_stripe_customer"] is False
    assert any(p["key"] == "pro" for p in body["available_plans"])


async def test_checkout_requires_stripe_configured(client: AsyncClient, db_session):
    token, workspace_id = await _signup_and_login(client, "billing2@example.com", "Billing2 Co")

    plan = await _get_plan(db_session, "pro")
    plan.stripe_price_id = "price_test_pro_unconfigured"
    await db_session.commit()

    with patch.object(settings, "stripe_secret_key", ""):
        response = await client.post(
            f"/api/v1/workspaces/{workspace_id}/billing/checkout",
            json={"plan_key": "pro"},
            headers={"Authorization": f"Bearer {token}"},
        )
    assert response.status_code == 503


async def test_checkout_rejects_unknown_plan(client: AsyncClient):
    token, workspace_id = await _signup_and_login(client, "billing3@example.com", "Billing3 Co")

    response = await client.post(
        f"/api/v1/workspaces/{workspace_id}/billing/checkout",
        json={"plan_key": "does-not-exist"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert response.status_code == 400


async def test_checkout_rejects_plan_without_stripe_price(client: AsyncClient):
    # "team" has no STRIPE_PRICE_TEAM configured in this test environment.
    token, workspace_id = await _signup_and_login(client, "billing4@example.com", "Billing4 Co")

    response = await client.post(
        f"/api/v1/workspaces/{workspace_id}/billing/checkout",
        json={"plan_key": "team"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert response.status_code == 400


async def test_checkout_success_returns_url(client: AsyncClient, db_session):
    token, workspace_id = await _signup_and_login(client, "billing5@example.com", "Billing5 Co")

    plan = await _get_plan(db_session, "pro")
    plan.stripe_price_id = "price_test_pro"
    await db_session.commit()

    with patch(
        "app.api.v1.endpoints.billing.stripe_service.create_checkout_session",
        new=AsyncMock(return_value="https://checkout.stripe.com/test-session"),
    ):
        response = await client.post(
            f"/api/v1/workspaces/{workspace_id}/billing/checkout",
            json={"plan_key": "pro"},
            headers={"Authorization": f"Bearer {token}"},
        )
    assert response.status_code == 200
    assert response.json()["checkout_url"] == "https://checkout.stripe.com/test-session"


async def test_checkout_requires_owner_role(client: AsyncClient, db_session):
    owner_token, workspace_id = await _signup_and_login(client, "billing6-owner@example.com", "Billing6 Co")

    plan = await _get_plan(db_session, "pro")
    plan.stripe_price_id = "price_test_pro"
    await db_session.commit()

    await client.post(
        f"/api/v1/workspaces/{workspace_id}/members",
        json={"email": "billing6-owner@example.com", "role": "ADMIN"},
        headers={"Authorization": f"Bearer {owner_token}"},
    )
    admin_token, _ = await _signup_and_login(client, "billing6-admin@example.com", "Admin6 Co")
    await client.post(
        f"/api/v1/workspaces/{workspace_id}/members",
        json={"email": "billing6-admin@example.com", "role": "ADMIN"},
        headers={"Authorization": f"Bearer {owner_token}"},
    )

    response = await client.post(
        f"/api/v1/workspaces/{workspace_id}/billing/checkout",
        json={"plan_key": "pro"},
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert response.status_code == 403


async def test_checkout_rejects_when_already_subscribed(client: AsyncClient, db_session):
    token, workspace_id = await _signup_and_login(client, "billing7@example.com", "Billing7 Co")

    plan = await _get_plan(db_session, "pro")
    plan.stripe_price_id = "price_test_pro"
    subscription = await _get_subscription(db_session, workspace_id)
    subscription.stripe_subscription_id = "sub_already"
    await db_session.commit()

    response = await client.post(
        f"/api/v1/workspaces/{workspace_id}/billing/checkout",
        json={"plan_key": "pro"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert response.status_code == 400


async def test_portal_requires_stripe_customer(client: AsyncClient):
    token, workspace_id = await _signup_and_login(client, "billing8@example.com", "Billing8 Co")

    response = await client.post(
        f"/api/v1/workspaces/{workspace_id}/billing/portal", headers={"Authorization": f"Bearer {token}"}
    )
    assert response.status_code == 400


async def test_portal_success(client: AsyncClient, db_session):
    token, workspace_id = await _signup_and_login(client, "billing9@example.com", "Billing9 Co")

    subscription = await _get_subscription(db_session, workspace_id)
    subscription.stripe_customer_id = "cus_test123"
    await db_session.commit()

    with patch(
        "app.api.v1.endpoints.billing.stripe_service.create_portal_session",
        new=AsyncMock(return_value="https://billing.stripe.com/test-portal"),
    ):
        response = await client.post(
            f"/api/v1/workspaces/{workspace_id}/billing/portal", headers={"Authorization": f"Bearer {token}"}
        )
    assert response.status_code == 200
    assert response.json()["portal_url"] == "https://billing.stripe.com/test-portal"


async def test_invoices_empty_without_stripe_customer(client: AsyncClient):
    token, workspace_id = await _signup_and_login(client, "billing10@example.com", "Billing10 Co")

    response = await client.get(
        f"/api/v1/workspaces/{workspace_id}/billing/invoices", headers={"Authorization": f"Bearer {token}"}
    )
    assert response.status_code == 200
    assert response.json() == []


async def test_invoices_success(client: AsyncClient, db_session):
    token, workspace_id = await _signup_and_login(client, "billing11@example.com", "Billing11 Co")

    subscription = await _get_subscription(db_session, workspace_id)
    subscription.stripe_customer_id = "cus_test456"
    await db_session.commit()

    fake_invoice = {
        "id": "in_test1",
        "amount_paid_cents": 1900,
        "currency": "usd",
        "status": "paid",
        "created_at": int(time.time()),
        "hosted_invoice_url": "https://invoice.stripe.com/test",
    }
    with patch(
        "app.api.v1.endpoints.billing.stripe_service.list_invoices",
        new=AsyncMock(return_value=[fake_invoice]),
    ):
        response = await client.get(
            f"/api/v1/workspaces/{workspace_id}/billing/invoices", headers={"Authorization": f"Bearer {token}"}
        )
    assert response.status_code == 200
    body = response.json()
    assert len(body) == 1
    assert body[0]["id"] == "in_test1"
    assert body[0]["amount_paid_cents"] == 1900


async def test_webhook_rejects_without_configured_secret(client: AsyncClient):
    payload = _event_payload("evt_1", "invoice.payment_failed", {"customer": "cus_x"})
    with patch.object(settings, "stripe_webhook_secret", ""):
        response = await client.post(
            "/api/v1/billing/webhook", content=payload, headers={"stripe-signature": "t=1,v1=bogus"}
        )
    assert response.status_code == 503


async def test_webhook_rejects_invalid_signature(client: AsyncClient):
    payload = _event_payload("evt_2", "invoice.payment_failed", {"customer": "cus_x"})
    with patch.object(settings, "stripe_webhook_secret", WEBHOOK_SECRET):
        response = await client.post(
            "/api/v1/billing/webhook", content=payload, headers={"stripe-signature": "t=1,v1=wrongsignature"}
        )
    assert response.status_code == 400


async def test_webhook_checkout_completed_activates_subscription(client: AsyncClient, db_session):
    token, workspace_id = await _signup_and_login(client, "billing12@example.com", "Billing12 Co")

    plan = await _get_plan(db_session, "pro")
    plan.stripe_price_id = "price_test_pro_webhook"
    await db_session.commit()

    session_obj = {
        "id": "cs_test1",
        "client_reference_id": workspace_id,
        "customer": "cus_webhook1",
        "subscription": "sub_webhook1",
        "metadata": {"workspace_id": workspace_id, "plan_key": "pro"},
    }
    payload = _event_payload("evt_checkout_1", "checkout.session.completed", session_obj)

    fake_stripe_subscription = {
        "id": "sub_webhook1",
        "status": "active",
        "current_period_start": int(time.time()),
        "current_period_end": int(time.time()) + 30 * 86400,
        "canceled_at": None,
        "items": {"data": [{"price": {"id": "price_test_pro_webhook"}}]},
    }

    with patch.object(settings, "stripe_webhook_secret", WEBHOOK_SECRET), patch(
        "app.services.billing_webhook_service.stripe_service.retrieve_subscription",
        new=AsyncMock(return_value=fake_stripe_subscription),
    ):
        response = await client.post(
            "/api/v1/billing/webhook", content=payload, headers={"stripe-signature": _sign(payload)}
        )
    assert response.status_code == 200

    overview = await client.get(f"/api/v1/workspaces/{workspace_id}/billing", headers={"Authorization": f"Bearer {token}"})
    body = overview.json()
    assert body["subscription"]["status"] == "ACTIVE"
    assert body["subscription"]["plan"]["key"] == "pro"
    assert body["has_stripe_customer"] is True


async def test_webhook_idempotent_on_duplicate_event_id(client: AsyncClient, db_session):
    token, workspace_id = await _signup_and_login(client, "billing13@example.com", "Billing13 Co")

    subscription = await _get_subscription(db_session, workspace_id)
    subscription.status = SubscriptionStatus.ACTIVE
    subscription.stripe_customer_id = "cus_dup1"
    await db_session.commit()

    payload = _event_payload("evt_dup_1", "invoice.payment_failed", {"customer": "cus_dup1"})

    with patch.object(settings, "stripe_webhook_secret", WEBHOOK_SECRET):
        first = await client.post("/api/v1/billing/webhook", content=payload, headers={"stripe-signature": _sign(payload)})
        second = await client.post("/api/v1/billing/webhook", content=payload, headers={"stripe-signature": _sign(payload)})
    assert first.status_code == 200
    assert second.status_code == 200

    alerts = await db_session.execute(select(Alert).where(Alert.workspace_id == uuid.UUID(workspace_id)))
    assert len(alerts.scalars().all()) == 1


async def test_webhook_invoice_payment_failed_sets_past_due_and_alerts(client: AsyncClient, db_session):
    token, workspace_id = await _signup_and_login(client, "billing14@example.com", "Billing14 Co")

    subscription = await _get_subscription(db_session, workspace_id)
    subscription.status = SubscriptionStatus.ACTIVE
    subscription.stripe_customer_id = "cus_failtest"
    await db_session.commit()

    payload = _event_payload("evt_fail_1", "invoice.payment_failed", {"customer": "cus_failtest"})
    with patch.object(settings, "stripe_webhook_secret", WEBHOOK_SECRET):
        response = await client.post("/api/v1/billing/webhook", content=payload, headers={"stripe-signature": _sign(payload)})
    assert response.status_code == 200

    overview = await client.get(f"/api/v1/workspaces/{workspace_id}/billing", headers={"Authorization": f"Bearer {token}"})
    assert overview.json()["subscription"]["status"] == "PAST_DUE"

    alerts = await client.get(f"/api/v1/workspaces/{workspace_id}/alerts", headers={"Authorization": f"Bearer {token}"})
    assert any(a["alert_type"] == "PAYMENT_FAILED" for a in alerts.json())


async def test_webhook_invoice_payment_succeeded_recovers_from_past_due(client: AsyncClient, db_session):
    token, workspace_id = await _signup_and_login(client, "billing15@example.com", "Billing15 Co")

    subscription = await _get_subscription(db_session, workspace_id)
    subscription.status = SubscriptionStatus.PAST_DUE
    subscription.stripe_customer_id = "cus_recovertest"
    await db_session.commit()

    payload = _event_payload("evt_recover_1", "invoice.payment_succeeded", {"customer": "cus_recovertest"})
    with patch.object(settings, "stripe_webhook_secret", WEBHOOK_SECRET):
        response = await client.post("/api/v1/billing/webhook", content=payload, headers={"stripe-signature": _sign(payload)})
    assert response.status_code == 200

    overview = await client.get(f"/api/v1/workspaces/{workspace_id}/billing", headers={"Authorization": f"Bearer {token}"})
    assert overview.json()["subscription"]["status"] == "ACTIVE"


async def test_webhook_subscription_deleted_cancels(client: AsyncClient, db_session):
    token, workspace_id = await _signup_and_login(client, "billing16@example.com", "Billing16 Co")

    subscription = await _get_subscription(db_session, workspace_id)
    subscription.status = SubscriptionStatus.ACTIVE
    subscription.stripe_subscription_id = "sub_deltest"
    subscription.stripe_customer_id = "cus_deltest"
    await db_session.commit()

    payload = _event_payload(
        "evt_del_1", "customer.subscription.deleted", {"id": "sub_deltest", "customer": "cus_deltest", "object": "subscription"}
    )
    with patch.object(settings, "stripe_webhook_secret", WEBHOOK_SECRET):
        response = await client.post("/api/v1/billing/webhook", content=payload, headers={"stripe-signature": _sign(payload)})
    assert response.status_code == 200

    overview = await client.get(f"/api/v1/workspaces/{workspace_id}/billing", headers={"Authorization": f"Bearer {token}"})
    assert overview.json()["subscription"]["status"] == "CANCELED"


async def test_analysis_limit_enforced_by_plan(client: AsyncClient, db_session, target_db_credentials):
    token, workspace_id = await _signup_and_login(client, "billing17@example.com", "Billing17 Co")

    trial_plan = await _get_plan(db_session, "trial")
    trial_plan.analysis_limit = 1
    await db_session.commit()

    connection_response = await client.post(
        f"/api/v1/workspaces/{workspace_id}/databases",
        json={
            "name": "Limit Test DB",
            "host": target_db_credentials["host"],
            "port": target_db_credentials["port"],
            "database_name": "querypilot_test",
            "username": target_db_credentials["username"],
            "password": target_db_credentials["password"],
            "ssl_mode": "prefer",
        },
        headers={"Authorization": f"Bearer {token}"},
    )
    connection_id = connection_response.json()["id"]

    first = await client.post(
        f"/api/v1/workspaces/{workspace_id}/databases/{connection_id}/analyze",
        json={"sql": "SELECT * FROM users"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert first.status_code == 201

    second = await client.post(
        f"/api/v1/workspaces/{workspace_id}/databases/{connection_id}/analyze",
        json={"sql": "SELECT * FROM users WHERE id = 1"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert second.status_code == 402


async def test_ai_optimization_limit_enforced_by_plan(client: AsyncClient, db_session, target_db_credentials):
    from app.services.ai.llm_client import AIRecommendationResult
    from app.services.ai.schemas import AIRecommendation

    token, workspace_id = await _signup_and_login(client, "billing18@example.com", "Billing18 Co")

    trial_plan = await _get_plan(db_session, "trial")
    trial_plan.ai_optimization_limit = 1
    await db_session.commit()

    connection_response = await client.post(
        f"/api/v1/workspaces/{workspace_id}/databases",
        json={
            "name": "AI Limit Test DB",
            "host": target_db_credentials["host"],
            "port": target_db_credentials["port"],
            "database_name": "querypilot_test",
            "username": target_db_credentials["username"],
            "password": target_db_credentials["password"],
            "ssl_mode": "prefer",
        },
        headers={"Authorization": f"Bearer {token}"},
    )
    connection_id = connection_response.json()["id"]

    analyze_response = await client.post(
        f"/api/v1/workspaces/{workspace_id}/databases/{connection_id}/analyze",
        json={"sql": "SELECT * FROM users"},
        headers={"Authorization": f"Bearer {token}"},
    )
    analysis_id = analyze_response.json()["id"]

    fake_result = AIRecommendationResult(
        recommendation=AIRecommendation(
            summary="ok",
            root_causes=["x"],
            recommendations=["y"],
            optimized_sql=None,
            index_recommendations=[],
            tradeoffs=[],
            risks=[],
            confidence=0.5,
            requires_benchmark=False,
        ),
        model="gemini-2.5-flash",
        input_tokens=10,
        output_tokens=10,
        estimated_cost_usd=0.001,
    )

    with patch("app.services.optimization_service.llm_client.get_recommendation", new=AsyncMock(return_value=fake_result)):
        first = await client.post(
            f"/api/v1/workspaces/{workspace_id}/databases/{connection_id}/analyses/{analysis_id}/recommendations",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert first.status_code == 201

        second = await client.post(
            f"/api/v1/workspaces/{workspace_id}/databases/{connection_id}/analyses/{analysis_id}/recommendations",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert second.status_code == 402
