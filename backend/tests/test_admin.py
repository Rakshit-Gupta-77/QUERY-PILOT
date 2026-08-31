import uuid

import pytest
from httpx import AsyncClient
from sqlalchemy import select

from app.models.agent import Agent
from app.models.audit import ErrorLog
from app.models.database_connection import DatabaseConnection
from app.models.enums import ConnectionTestStatus, SubscriptionStatus
from app.models.optimization import OptimizationRecommendation
from app.models.plan import Plan
from app.models.query_intelligence import QueryAnalysis
from app.models.subscription import Subscription
from app.models.user import User

pytestmark = pytest.mark.asyncio


async def _signup_and_login(client: AsyncClient, email: str, workspace_name: str) -> tuple[str, str]:
    await client.post(
        "/api/v1/auth/signup",
        json={"email": email, "password": "Sup3rSecret1", "full_name": "Test User", "workspace_name": workspace_name},
    )
    login = await client.post("/api/v1/auth/login", json={"email": email, "password": "Sup3rSecret1"})
    token = login.json()["access_token"]
    workspaces = await client.get("/api/v1/workspaces", headers={"Authorization": f"Bearer {token}"})
    return token, workspaces.json()[0]["id"]


async def _make_admin(db_session, email: str) -> None:
    result = await db_session.execute(select(User).where(User.email == email))
    user = result.scalar_one()
    user.is_superadmin = True
    await db_session.commit()


async def test_non_admin_gets_403_on_admin_endpoints(client: AsyncClient):
    token, _ = await _signup_and_login(client, "adm1@example.com", "Adm1 Co")

    for path in ["/api/v1/admin/users", "/api/v1/admin/workspaces", "/api/v1/admin/system-health"]:
        response = await client.get(path, headers={"Authorization": f"Bearer {token}"})
        assert response.status_code == 403, path


async def test_unauthenticated_gets_401_on_admin_endpoints(client: AsyncClient):
    response = await client.get("/api/v1/admin/users")
    assert response.status_code == 401


async def test_admin_can_list_users(client: AsyncClient, db_session):
    token, _ = await _signup_and_login(client, "adm2@example.com", "Adm2 Co")
    await _make_admin(db_session, "adm2@example.com")

    response = await client.get("/api/v1/admin/users", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 200
    body = response.json()
    assert body["total"] >= 1
    emails = [u["email"] for u in body["items"]]
    assert "adm2@example.com" in emails
    admin_row = next(u for u in body["items"] if u["email"] == "adm2@example.com")
    assert admin_row["is_superadmin"] is True
    assert admin_row["workspace_count"] == 1


async def test_admin_search_filters_users(client: AsyncClient, db_session):
    token, _ = await _signup_and_login(client, "adm3-admin@example.com", "Adm3 Co")
    await _make_admin(db_session, "adm3-admin@example.com")
    await _signup_and_login(client, "adm3-other@example.com", "Adm3Other Co")

    response = await client.get(
        "/api/v1/admin/users", params={"search": "adm3-other"}, headers={"Authorization": f"Bearer {token}"}
    )
    assert response.status_code == 200
    emails = [u["email"] for u in response.json()["items"]]
    assert emails == ["adm3-other@example.com"]


async def test_admin_can_suspend_and_unsuspend_a_user(client: AsyncClient, db_session):
    admin_token, _ = await _signup_and_login(client, "adm4-admin@example.com", "Adm4 Co")
    await _make_admin(db_session, "adm4-admin@example.com")
    await _signup_and_login(client, "adm4-target@example.com", "Adm4Target Co")

    result = await db_session.execute(select(User).where(User.email == "adm4-target@example.com"))
    target_id = result.scalar_one().id

    suspend = await client.post(
        f"/api/v1/admin/users/{target_id}/suspend", headers={"Authorization": f"Bearer {admin_token}"}
    )
    assert suspend.status_code == 200
    assert suspend.json()["is_active"] is False

    login_attempt = await client.post(
        "/api/v1/auth/login", json={"email": "adm4-target@example.com", "password": "Sup3rSecret1"}
    )
    assert login_attempt.status_code == 403

    unsuspend = await client.post(
        f"/api/v1/admin/users/{target_id}/unsuspend", headers={"Authorization": f"Bearer {admin_token}"}
    )
    assert unsuspend.status_code == 200
    assert unsuspend.json()["is_active"] is True

    login_again = await client.post(
        "/api/v1/auth/login", json={"email": "adm4-target@example.com", "password": "Sup3rSecret1"}
    )
    assert login_again.status_code == 200


async def test_admin_cannot_suspend_self(client: AsyncClient, db_session):
    admin_token, _ = await _signup_and_login(client, "adm5@example.com", "Adm5 Co")
    await _make_admin(db_session, "adm5@example.com")

    result = await db_session.execute(select(User).where(User.email == "adm5@example.com"))
    admin_id = result.scalar_one().id

    response = await client.post(
        f"/api/v1/admin/users/{admin_id}/suspend", headers={"Authorization": f"Bearer {admin_token}"}
    )
    assert response.status_code == 400


async def test_suspend_requires_admin_role(client: AsyncClient, db_session):
    token, _ = await _signup_and_login(client, "adm6@example.com", "Adm6 Co")
    result = await db_session.execute(select(User).where(User.email == "adm6@example.com"))
    user_id = result.scalar_one().id

    response = await client.post(f"/api/v1/admin/users/{user_id}/suspend", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 403


async def test_admin_workspaces_list_shows_plan_and_subscription(client: AsyncClient, db_session):
    admin_token, workspace_id = await _signup_and_login(client, "adm7@example.com", "Adm7 Co")
    await _make_admin(db_session, "adm7@example.com")

    response = await client.get("/api/v1/admin/workspaces", headers={"Authorization": f"Bearer {admin_token}"})
    assert response.status_code == 200
    body = response.json()
    row = next(w for w in body["items"] if w["id"] == workspace_id)
    assert row["plan_key"] == "trial"
    assert row["subscription_status"] == "TRIALING"
    assert row["member_count"] == 1


async def test_admin_subscription_overview_computes_mrr(client: AsyncClient, db_session):
    admin_token, workspace_id = await _signup_and_login(client, "adm8@example.com", "Adm8 Co")
    await _make_admin(db_session, "adm8@example.com")

    pro_plan = (await db_session.execute(select(Plan).where(Plan.key == "pro"))).scalar_one()
    subscription = (await db_session.execute(select(Subscription).where(Subscription.workspace_id == uuid.UUID(workspace_id)))).scalar_one()
    subscription.plan_id = pro_plan.id
    subscription.status = SubscriptionStatus.ACTIVE
    await db_session.commit()

    response = await client.get("/api/v1/admin/subscriptions/overview", headers={"Authorization": f"Bearer {admin_token}"})
    assert response.status_code == 200
    body = response.json()
    assert body["mrr_cents"] >= pro_plan.price_cents
    assert body["by_plan"]["pro"]["by_status"]["ACTIVE"] >= 1


async def test_admin_ai_usage_overview_aggregates_real_recommendations(client: AsyncClient, db_session, target_db_credentials):
    admin_token, workspace_id = await _signup_and_login(client, "adm9@example.com", "Adm9 Co")
    await _make_admin(db_session, "adm9@example.com")

    connection = DatabaseConnection(
        workspace_id=uuid.UUID(workspace_id), name="c", host="h", port=5432, database_name="d", username="u",
        encrypted_password="x",
    )
    db_session.add(connection)
    await db_session.flush()
    user_result = await db_session.execute(select(User).where(User.email == "adm9@example.com"))
    analysis = QueryAnalysis(
        connection_id=connection.id, created_by_user_id=user_result.scalar_one().id, raw_sql="SELECT 1",
        fingerprint_text="SELECT ?", safety_class="SAFE_READ", executed=True, plan_json={"Node Type": "Result"},
        findings_json=[],
    )
    db_session.add(analysis)
    await db_session.flush()
    recommendation = OptimizationRecommendation(
        analysis_id=analysis.id, summary="s", root_causes=[], recommendations=[], optimized_sql=None,
        index_recommendations=[], tradeoffs=[], risks=[], confidence=0.5, requires_benchmark=False,
        model="gemini-2.5-flash", input_tokens=100, output_tokens=50, estimated_cost_usd=0.01,
    )
    db_session.add(recommendation)
    await db_session.commit()

    response = await client.get("/api/v1/admin/usage/ai", headers={"Authorization": f"Bearer {admin_token}"})
    assert response.status_code == 200
    by_model = {row["model"]: row for row in response.json()["by_model"]}
    assert by_model["gemini-2.5-flash"]["recommendation_count"] >= 1
    assert by_model["gemini-2.5-flash"]["input_tokens"] >= 100


async def test_admin_database_connections_list(client: AsyncClient, db_session):
    admin_token, workspace_id = await _signup_and_login(client, "adm10@example.com", "Adm10 Co")
    await _make_admin(db_session, "adm10@example.com")

    connection = DatabaseConnection(
        workspace_id=uuid.UUID(workspace_id), name="Prod", host="db.internal", port=5432, database_name="d",
        username="u", encrypted_password="x", last_test_status=ConnectionTestStatus.FAILED,
    )
    db_session.add(connection)
    await db_session.commit()

    response = await client.get("/api/v1/admin/database-connections", headers={"Authorization": f"Bearer {admin_token}"})
    assert response.status_code == 200
    row = next(c for c in response.json()["items"] if c["name"] == "Prod")
    assert row["workspace_name"] == "Adm10 Co"
    assert row["last_test_status"] == "FAILED"


async def test_admin_failed_integrations_surfaces_failed_connection_and_stale_agent(client: AsyncClient, db_session):
    from datetime import datetime, timedelta, timezone

    admin_token, workspace_id = await _signup_and_login(client, "adm11@example.com", "Adm11 Co")
    await _make_admin(db_session, "adm11@example.com")

    connection = DatabaseConnection(
        workspace_id=uuid.UUID(workspace_id), name="Broken", host="h", port=5432, database_name="d", username="u",
        encrypted_password="x", last_test_status=ConnectionTestStatus.FAILED,
    )
    agent_connection = DatabaseConnection(
        workspace_id=uuid.UUID(workspace_id), name="Agent DB", host="h2", port=5432, database_name="d2", username="u2",
        encrypted_password="x", connection_mode="AGENT",
    )
    db_session.add_all([connection, agent_connection])
    await db_session.flush()
    stale_agent = Agent(
        workspace_id=uuid.UUID(workspace_id), connection_id=agent_connection.id, key_prefix="abcd1234",
        hashed_api_key="hash", last_seen_at=datetime.now(timezone.utc) - timedelta(hours=1),
    )
    db_session.add(stale_agent)
    await db_session.commit()

    response = await client.get("/api/v1/admin/failed-integrations", headers={"Authorization": f"Bearer {admin_token}"})
    assert response.status_code == 200
    body = response.json()
    assert any(c["name"] == "Broken" for c in body["failed_connections"])
    assert any(a["connection_name"] == "Agent DB" for a in body["disconnected_agents"])


async def test_admin_agents_list(client: AsyncClient, db_session):
    admin_token, workspace_id = await _signup_and_login(client, "adm12@example.com", "Adm12 Co")
    await _make_admin(db_session, "adm12@example.com")

    connection = DatabaseConnection(
        workspace_id=uuid.UUID(workspace_id), name="Agent DB", host="h", port=5432, database_name="d", username="u",
        encrypted_password="x", connection_mode="AGENT",
    )
    db_session.add(connection)
    await db_session.flush()
    agent = Agent(workspace_id=uuid.UUID(workspace_id), connection_id=connection.id, key_prefix="zzzz9999", hashed_api_key="hash")
    db_session.add(agent)
    await db_session.commit()

    response = await client.get("/api/v1/admin/agents", headers={"Authorization": f"Bearer {admin_token}"})
    assert response.status_code == 200
    row = next(a for a in response.json() if a["connection_name"] == "Agent DB")
    assert row["status"] == "PENDING"
    assert row["workspace_name"] == "Adm12 Co"


async def test_admin_alerts_list(client: AsyncClient, db_session):
    from app.models.monitoring import Alert

    admin_token, workspace_id = await _signup_and_login(client, "adm13@example.com", "Adm13 Co")
    await _make_admin(db_session, "adm13@example.com")

    alert = Alert(
        workspace_id=uuid.UUID(workspace_id), connection_id=None, alert_type="REGRESSION", severity="HIGH",
        title="Something slowed down", message="details",
    )
    db_session.add(alert)
    await db_session.commit()

    response = await client.get("/api/v1/admin/alerts", headers={"Authorization": f"Bearer {admin_token}"})
    assert response.status_code == 200
    row = next(a for a in response.json()["items"] if a["title"] == "Something slowed down")
    assert row["workspace_name"] == "Adm13 Co"


async def test_admin_error_logs_list(client: AsyncClient, db_session):
    admin_token, _ = await _signup_and_login(client, "adm14@example.com", "Adm14 Co")
    await _make_admin(db_session, "adm14@example.com")

    db_session.add(ErrorLog(path="/api/v1/whatever", method="POST", status_code=500, error_message="boom"))
    await db_session.commit()

    response = await client.get("/api/v1/admin/error-logs", headers={"Authorization": f"Bearer {admin_token}"})
    assert response.status_code == 200
    assert any(e["error_message"] == "boom" for e in response.json()["items"])


async def test_admin_system_health_reflects_real_counts(client: AsyncClient, db_session):
    admin_token, _ = await _signup_and_login(client, "adm15@example.com", "Adm15 Co")
    await _make_admin(db_session, "adm15@example.com")

    response = await client.get("/api/v1/admin/system-health", headers={"Authorization": f"Bearer {admin_token}"})
    assert response.status_code == 200
    body = response.json()
    assert body["total_users"] >= 1
    assert body["total_workspaces"] >= 1
    assert body["trialing_subscriptions"] >= 1


async def test_audit_log_captures_signup_login_and_membership_changes(client: AsyncClient, db_session):
    owner_token, workspace_id = await _signup_and_login(client, "adm16-owner@example.com", "Adm16 Co")
    await _make_admin(db_session, "adm16-owner@example.com")

    await _signup_and_login(client, "adm16-member@example.com", "Adm16Member Co")
    await client.post(
        f"/api/v1/workspaces/{workspace_id}/members",
        json={"email": "adm16-member@example.com", "role": "VIEWER"},
        headers={"Authorization": f"Bearer {owner_token}"},
    )

    response = await client.get("/api/v1/admin/audit-logs", headers={"Authorization": f"Bearer {owner_token}"})
    assert response.status_code == 200
    actions = [row["action"] for row in response.json()["items"]]
    assert "user.signup" in actions
    assert "user.login" in actions
    assert "member.invited" in actions


async def test_audit_log_records_role_change_and_removal(client: AsyncClient, db_session):
    owner_token, workspace_id = await _signup_and_login(client, "adm17-owner@example.com", "Adm17 Co")
    await _make_admin(db_session, "adm17-owner@example.com")
    await _signup_and_login(client, "adm17-member@example.com", "Adm17Member Co")

    invite = await client.post(
        f"/api/v1/workspaces/{workspace_id}/members",
        json={"email": "adm17-member@example.com", "role": "VIEWER"},
        headers={"Authorization": f"Bearer {owner_token}"},
    )
    member_id = invite.json()["id"]

    await client.patch(
        f"/api/v1/workspaces/{workspace_id}/members/{member_id}",
        json={"role": "DEVELOPER"},
        headers={"Authorization": f"Bearer {owner_token}"},
    )
    await client.delete(
        f"/api/v1/workspaces/{workspace_id}/members/{member_id}", headers={"Authorization": f"Bearer {owner_token}"}
    )

    response = await client.get("/api/v1/admin/audit-logs", headers={"Authorization": f"Bearer {owner_token}"})
    actions = [row["action"] for row in response.json()["items"]]
    assert "member.role_changed" in actions
    assert "member.removed" in actions


async def test_admin_suspend_action_is_itself_audited(client: AsyncClient, db_session):
    admin_token, _ = await _signup_and_login(client, "adm18-admin@example.com", "Adm18 Co")
    await _make_admin(db_session, "adm18-admin@example.com")
    await _signup_and_login(client, "adm18-target@example.com", "Adm18Target Co")
    target_id = (await db_session.execute(select(User).where(User.email == "adm18-target@example.com"))).scalar_one().id

    await client.post(f"/api/v1/admin/users/{target_id}/suspend", headers={"Authorization": f"Bearer {admin_token}"})

    response = await client.get("/api/v1/admin/audit-logs", headers={"Authorization": f"Bearer {admin_token}"})
    actions = [row["action"] for row in response.json()["items"]]
    assert "admin.user_suspended" in actions


async def test_promote_admin_script_grants_and_revokes(engine):
    from unittest.mock import patch

    from sqlalchemy.ext.asyncio import async_sessionmaker

    from app.scripts.promote_admin import promote_admin

    session_factory = async_sessionmaker(bind=engine, expire_on_commit=False, autoflush=False)
    async with session_factory() as setup_session:
        user = User(email="script-target@example.com", password_hash="x", full_name="Script Target")
        setup_session.add(user)
        await setup_session.commit()

    with patch("app.scripts.promote_admin.AsyncSessionLocal", session_factory):
        await promote_admin("script-target@example.com")

    async with session_factory() as check_session:
        result = await check_session.execute(select(User).where(User.email == "script-target@example.com"))
        assert result.scalar_one().is_superadmin is True

    with patch("app.scripts.promote_admin.AsyncSessionLocal", session_factory):
        await promote_admin("script-target@example.com", revoke=True)

    async with session_factory() as check_session:
        result = await check_session.execute(select(User).where(User.email == "script-target@example.com"))
        assert result.scalar_one().is_superadmin is False


async def test_promote_admin_script_rejects_unknown_email(engine):
    from sqlalchemy.ext.asyncio import async_sessionmaker

    from app.scripts.promote_admin import promote_admin

    session_factory = async_sessionmaker(bind=engine, expire_on_commit=False, autoflush=False)
    from unittest.mock import patch

    with patch("app.scripts.promote_admin.AsyncSessionLocal", session_factory):
        with pytest.raises(SystemExit):
            await promote_admin("nobody-here@example.com")
