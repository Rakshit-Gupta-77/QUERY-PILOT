
import pytest
from httpx import AsyncClient
from sqlalchemy import select

from app.models.plan import Plan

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


def _user_id_from_token(token: str) -> str:
    import jwt as pyjwt

    return pyjwt.decode(token, options={"verify_signature": False})["sub"]


async def _enable_private_agent(db_session, plan_key: str = "trial") -> None:
    result = await db_session.execute(select(Plan).where(Plan.key == plan_key))
    plan = result.scalar_one()
    plan.private_agent_available = True
    await db_session.commit()


async def _create_agent_connection(client: AsyncClient, token: str, workspace_id: str) -> dict:
    response = await client.post(
        f"/api/v1/workspaces/{workspace_id}/agents/connections",
        json={"name": "Warehouse DB", "host": "db.internal", "port": 5432, "database_name": "app", "username": "readonly"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert response.status_code == 201, response.text
    return response.json()


async def test_create_agent_connection_requires_plan_feature(client: AsyncClient):
    token, workspace_id = await _signup_and_login(client, "agent1@example.com", "Agent1 Co")

    response = await client.post(
        f"/api/v1/workspaces/{workspace_id}/agents/connections",
        json={"name": "DB", "host": "h", "port": 5432, "database_name": "d", "username": "u"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert response.status_code == 402


async def test_create_agent_connection_success_returns_enrollment_token(client: AsyncClient, db_session):
    await _enable_private_agent(db_session)
    token, workspace_id = await _signup_and_login(client, "agent2@example.com", "Agent2 Co")

    body = await _create_agent_connection(client, token, workspace_id)
    assert body["connection_id"]
    assert body["enrollment_token"]


async def test_create_agent_connection_requires_admin_role(client: AsyncClient, db_session):
    await _enable_private_agent(db_session)
    owner_token, workspace_id = await _signup_and_login(client, "agent3-owner@example.com", "Agent3 Co")
    await client.post(
        f"/api/v1/workspaces/{workspace_id}/members",
        json={"email": "agent3-owner@example.com", "role": "DEVELOPER"},
        headers={"Authorization": f"Bearer {owner_token}"},
    )
    dev_token, _ = await _signup_and_login(client, "agent3-dev@example.com", "Dev3 Co")
    await client.post(
        f"/api/v1/workspaces/{workspace_id}/members",
        json={"email": "agent3-dev@example.com", "role": "DEVELOPER"},
        headers={"Authorization": f"Bearer {owner_token}"},
    )

    response = await client.post(
        f"/api/v1/workspaces/{workspace_id}/agents/connections",
        json={"name": "DB", "host": "h", "port": 5432, "database_name": "d", "username": "u"},
        headers={"Authorization": f"Bearer {dev_token}"},
    )
    assert response.status_code == 403


async def test_enroll_with_invalid_token_rejected(client: AsyncClient):
    response = await client.post("/api/v1/agent/enroll", json={"enrollment_token": "not-a-real-token"})
    assert response.status_code == 401


async def test_enroll_success_and_appears_pending(client: AsyncClient, db_session):
    await _enable_private_agent(db_session)
    token, workspace_id = await _signup_and_login(client, "agent4@example.com", "Agent4 Co")
    connection = await _create_agent_connection(client, token, workspace_id)

    enroll = await client.post("/api/v1/agent/enroll", json={"enrollment_token": connection["enrollment_token"]})
    assert enroll.status_code == 200
    assert enroll.json()["api_key"].startswith("qp_")

    agents = await client.get(f"/api/v1/workspaces/{workspace_id}/agents", headers={"Authorization": f"Bearer {token}"})
    assert agents.status_code == 200
    body = agents.json()
    assert len(body) == 1
    assert body[0]["status"] == "PENDING"


async def test_heartbeat_requires_valid_api_key(client: AsyncClient):
    response = await client.post(
        "/api/v1/agent/heartbeat",
        json={"version": "1.0.0", "postgres_version": "PostgreSQL 16.0", "pg_stat_statements_available": True},
        headers={"Authorization": "Bearer qp_bogus"},
    )
    assert response.status_code == 401


async def test_heartbeat_updates_status_to_connected(client: AsyncClient, db_session):
    await _enable_private_agent(db_session)
    token, workspace_id = await _signup_and_login(client, "agent5@example.com", "Agent5 Co")
    connection = await _create_agent_connection(client, token, workspace_id)
    enroll = await client.post("/api/v1/agent/enroll", json={"enrollment_token": connection["enrollment_token"]})
    api_key = enroll.json()["api_key"]

    heartbeat = await client.post(
        "/api/v1/agent/heartbeat",
        json={"version": "1.2.3", "postgres_version": "PostgreSQL 16.1", "pg_stat_statements_available": True},
        headers={"Authorization": f"Bearer {api_key}"},
    )
    assert heartbeat.status_code == 204

    agents = await client.get(f"/api/v1/workspaces/{workspace_id}/agents", headers={"Authorization": f"Bearer {token}"})
    body = agents.json()[0]
    assert body["status"] == "CONNECTED"
    assert body["agent_version"] == "1.2.3"
    assert body["postgres_version"] == "PostgreSQL 16.1"
    assert body["pg_stat_statements_available"] is True


async def test_query_stats_ingestion_reuses_existing_pipeline(client: AsyncClient, db_session):
    await _enable_private_agent(db_session)
    token, workspace_id = await _signup_and_login(client, "agent6@example.com", "Agent6 Co")
    connection = await _create_agent_connection(client, token, workspace_id)
    enroll = await client.post("/api/v1/agent/enroll", json={"enrollment_token": connection["enrollment_token"]})
    api_key = enroll.json()["api_key"]

    response = await client.post(
        "/api/v1/agent/query-stats",
        json={
            "stats": [
                {
                    "query": "SELECT * FROM users WHERE id = $1",
                    "calls": 42,
                    "total_exec_time_ms": 420.0,
                    "mean_exec_time_ms": 10.0,
                    "min_exec_time_ms": 5.0,
                    "max_exec_time_ms": 20.0,
                    "rows": 42,
                    "shared_blks_hit": 100,
                    "shared_blks_read": 5,
                }
            ]
        },
        headers={"Authorization": f"Bearer {api_key}"},
    )
    assert response.status_code == 200
    assert response.json()["ingested_count"] == 1

    stats = await client.get(
        f"/api/v1/workspaces/{workspace_id}/databases/{connection['connection_id']}/query-stats",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert stats.status_code == 200
    assert len(stats.json()) == 1
    assert stats.json()[0]["calls"] == 42


async def test_enqueue_explain_requires_enrolled_agent(client: AsyncClient, db_session):
    await _enable_private_agent(db_session)
    token, workspace_id = await _signup_and_login(client, "agent7@example.com", "Agent7 Co")
    connection = await _create_agent_connection(client, token, workspace_id)

    response = await client.post(
        f"/api/v1/workspaces/{workspace_id}/agents/{connection['connection_id']}/analyze",
        json={"sql": "SELECT 1"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert response.status_code == 404


async def test_enqueue_explain_rejects_non_select(client: AsyncClient, db_session):
    await _enable_private_agent(db_session)
    token, workspace_id = await _signup_and_login(client, "agent8@example.com", "Agent8 Co")
    connection = await _create_agent_connection(client, token, workspace_id)
    await client.post("/api/v1/agent/enroll", json={"enrollment_token": connection["enrollment_token"]})

    response = await client.post(
        f"/api/v1/workspaces/{workspace_id}/agents/{connection['connection_id']}/analyze",
        json={"sql": "DELETE FROM users"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert response.status_code == 400


async def test_full_explain_via_agent_flow(client: AsyncClient, db_session):
    await _enable_private_agent(db_session)
    token, workspace_id = await _signup_and_login(client, "agent9@example.com", "Agent9 Co")
    connection = await _create_agent_connection(client, token, workspace_id)
    enroll = await client.post("/api/v1/agent/enroll", json={"enrollment_token": connection["enrollment_token"]})
    api_key = enroll.json()["api_key"]

    enqueue = await client.post(
        f"/api/v1/workspaces/{workspace_id}/agents/{connection['connection_id']}/analyze",
        json={"sql": "SELECT * FROM users WHERE id = 1"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert enqueue.status_code == 202
    command_id = enqueue.json()["id"]
    assert enqueue.json()["status"] == "PENDING"

    pending = await client.get("/api/v1/agent/commands", headers={"Authorization": f"Bearer {api_key}"})
    assert pending.status_code == 200
    assert len(pending.json()) == 1
    assert pending.json()[0]["id"] == command_id
    assert pending.json()[0]["sql_text"] == "SELECT * FROM users WHERE id = 1"

    fake_plan = {"Node Type": "Seq Scan", "Relation Name": "users", "Actual Total Time": 1.23}
    result = await client.post(
        f"/api/v1/agent/commands/{command_id}/result",
        json={"succeeded": True, "plan_json": fake_plan, "planning_time_ms": 0.5, "execution_time_ms": 1.23},
        headers={"Authorization": f"Bearer {api_key}"},
    )
    assert result.status_code == 204

    status_check = await client.get(
        f"/api/v1/workspaces/{workspace_id}/agents/{connection['connection_id']}/analyze/{command_id}",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert status_check.json()["status"] == "COMPLETED"

    # Command result posted back — command queue no longer shows it as pending.
    pending_after = await client.get("/api/v1/agent/commands", headers={"Authorization": f"Bearer {api_key}"})
    assert pending_after.json() == []

    # And it shows up in the same "analyses" list the direct-connect flow uses.
    analyses = await client.get(
        f"/api/v1/workspaces/{workspace_id}/databases/{connection['connection_id']}/analyses",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert analyses.status_code == 200
    assert len(analyses.json()) == 1
    assert analyses.json()[0]["raw_sql"] == "SELECT * FROM users WHERE id = 1"
    assert analyses.json()[0]["plan_json"]["Node Type"] == "Seq Scan"


async def test_agent_mode_connection_rejects_direct_test(client: AsyncClient, db_session):
    await _enable_private_agent(db_session)
    token, workspace_id = await _signup_and_login(client, "agent10@example.com", "Agent10 Co")
    connection = await _create_agent_connection(client, token, workspace_id)

    response = await client.post(
        f"/api/v1/workspaces/{workspace_id}/databases/{connection['connection_id']}/test",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert response.status_code == 400


async def test_agent_mode_connection_rejects_direct_discover(client: AsyncClient, db_session):
    await _enable_private_agent(db_session)
    token, workspace_id = await _signup_and_login(client, "agent11@example.com", "Agent11 Co")
    connection = await _create_agent_connection(client, token, workspace_id)

    response = await client.post(
        f"/api/v1/workspaces/{workspace_id}/databases/{connection['connection_id']}/discover",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert response.status_code == 400


async def test_agent_mode_connection_rejects_direct_analyze(client: AsyncClient, db_session):
    await _enable_private_agent(db_session)
    token, workspace_id = await _signup_and_login(client, "agent12@example.com", "Agent12 Co")
    connection = await _create_agent_connection(client, token, workspace_id)

    response = await client.post(
        f"/api/v1/workspaces/{workspace_id}/databases/{connection['connection_id']}/analyze",
        json={"sql": "SELECT 1"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert response.status_code == 400


async def test_rotate_agent_enrollment_produces_new_working_token(client: AsyncClient, db_session):
    await _enable_private_agent(db_session)
    token, workspace_id = await _signup_and_login(client, "agent13@example.com", "Agent13 Co")
    connection = await _create_agent_connection(client, token, workspace_id)
    first_enroll = await client.post("/api/v1/agent/enroll", json={"enrollment_token": connection["enrollment_token"]})
    old_api_key = first_enroll.json()["api_key"]

    rotate = await client.post(
        f"/api/v1/workspaces/{workspace_id}/agents/{connection['connection_id']}/rotate",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert rotate.status_code == 200
    second_enroll = await client.post("/api/v1/agent/enroll", json={"enrollment_token": rotate.json()["enrollment_token"]})
    assert second_enroll.status_code == 200
    new_api_key = second_enroll.json()["api_key"]
    assert new_api_key != old_api_key

    # Old key no longer authenticates once rotated.
    old_key_heartbeat = await client.post(
        "/api/v1/agent/heartbeat",
        json={"version": "1.0.0"},
        headers={"Authorization": f"Bearer {old_api_key}"},
    )
    assert old_key_heartbeat.status_code == 401

    new_key_heartbeat = await client.post(
        "/api/v1/agent/heartbeat",
        json={"version": "1.0.0"},
        headers={"Authorization": f"Bearer {new_api_key}"},
    )
    assert new_key_heartbeat.status_code == 204
