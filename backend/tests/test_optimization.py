from unittest.mock import AsyncMock, patch

import pytest
from httpx import AsyncClient

from app.services.ai.llm_client import AIRecommendationResult
from app.services.ai.schemas import AIRecommendation, IndexRecommendation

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


async def _create_connection(client: AsyncClient, token: str, workspace_id: str, creds: dict) -> str:
    response = await client.post(
        f"/api/v1/workspaces/{workspace_id}/databases",
        json={
            "name": "Test Postgres",
            "host": creds["host"],
            "port": creds["port"],
            "database_name": "querypilot_test",
            "username": creds["username"],
            "password": creds["password"],
            "ssl_mode": "prefer",
        },
        headers={"Authorization": f"Bearer {token}"},
    )
    assert response.status_code == 201
    return response.json()["id"]


async def _analyze(client: AsyncClient, token: str, workspace_id: str, connection_id: str, sql: str) -> str:
    response = await client.post(
        f"/api/v1/workspaces/{workspace_id}/databases/{connection_id}/analyze",
        json={"sql": sql},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert response.status_code == 201
    return response.json()["id"]


def _fake_recommendation(*, unsafe: bool = False) -> AIRecommendationResult:
    if unsafe:
        recommendation = AIRecommendation(
            summary="This query has a problem.",
            root_causes=["No index on full_name"],
            recommendations=["Add an index"],
            optimized_sql="DELETE FROM users",  # deliberately unsafe — must be filtered
            index_recommendations=[
                IndexRecommendation(
                    table="users",
                    columns=["full_name"],
                    create_index_sql="DROP TABLE users",  # deliberately unsafe — must be filtered
                    rationale="not real",
                )
            ],
            tradeoffs=["Write overhead"],
            risks=["None"],
            confidence=0.5,
            requires_benchmark=True,
        )
    else:
        recommendation = AIRecommendation(
            summary="Sequential scan on users.full_name — add an index.",
            root_causes=["No index covers the full_name filter"],
            recommendations=["Create a b-tree index on users.full_name"],
            optimized_sql="SELECT id, email, full_name FROM users WHERE full_name = 'nobody'",
            index_recommendations=[
                IndexRecommendation(
                    table="users",
                    columns=["full_name"],
                    create_index_sql="CREATE INDEX idx_users_full_name_test ON users (full_name)",
                    rationale="Speeds up equality filters on full_name.",
                )
            ],
            tradeoffs=["Slightly slower writes to users"],
            risks=["Index only helps if full_name has good selectivity"],
            confidence=0.8,
            requires_benchmark=True,
        )
    return AIRecommendationResult(
        recommendation=recommendation, model="gemini-3.7-flash", input_tokens=500, output_tokens=200, estimated_cost_usd=0.0075
    )


async def test_recommendation_requires_configured_api_key(client: AsyncClient, target_db_credentials):
    # Explicitly simulate no GEMINI_API_KEY being configured, regardless of what's
    # actually set in this environment's .env — this exercises the real
    # "AI service unavailable" path with no mocking of get_recommendation itself.
    token, workspace_id = await _signup_and_login(client, "ai1@example.com", "AI1 Co")
    connection_id = await _create_connection(client, token, workspace_id, target_db_credentials)
    analysis_id = await _analyze(client, token, workspace_id, connection_id, "SELECT * FROM users")

    with patch("app.services.ai.llm_client.settings.gemini_api_key", ""):
        response = await client.post(
            f"/api/v1/workspaces/{workspace_id}/databases/{connection_id}/analyses/{analysis_id}/recommendations",
            headers={"Authorization": f"Bearer {token}"},
        )
    assert response.status_code == 503


async def test_generate_recommendation_persists_evidence_and_cost(client: AsyncClient, target_db_credentials):
    token, workspace_id = await _signup_and_login(client, "ai2@example.com", "AI2 Co")
    connection_id = await _create_connection(client, token, workspace_id, target_db_credentials)
    analysis_id = await _analyze(
        client, token, workspace_id, connection_id, "SELECT * FROM users WHERE full_name = 'nobody'"
    )

    with patch("app.services.optimization_service.llm_client.get_recommendation", new=AsyncMock(return_value=_fake_recommendation())):
        response = await client.post(
            f"/api/v1/workspaces/{workspace_id}/databases/{connection_id}/analyses/{analysis_id}/recommendations",
            headers={"Authorization": f"Bearer {token}"},
        )

    assert response.status_code == 201
    body = response.json()
    assert body["summary"]
    assert len(body["index_recommendations"]) == 1
    assert body["model"] == "gemini-3.7-flash"
    assert body["input_tokens"] == 500
    assert body["estimated_cost_usd"] > 0


async def test_unsafe_ai_output_is_filtered(client: AsyncClient, target_db_credentials):
    token, workspace_id = await _signup_and_login(client, "ai3@example.com", "AI3 Co")
    connection_id = await _create_connection(client, token, workspace_id, target_db_credentials)
    analysis_id = await _analyze(client, token, workspace_id, connection_id, "SELECT * FROM users")

    with patch(
        "app.services.optimization_service.llm_client.get_recommendation",
        new=AsyncMock(return_value=_fake_recommendation(unsafe=True)),
    ):
        response = await client.post(
            f"/api/v1/workspaces/{workspace_id}/databases/{connection_id}/analyses/{analysis_id}/recommendations",
            headers={"Authorization": f"Bearer {token}"},
        )

    assert response.status_code == 201
    body = response.json()
    assert body["optimized_sql"] is None
    assert body["index_recommendations"] == []


async def test_generate_recommendation_requires_developer_role(client: AsyncClient, target_db_credentials):
    owner_token, workspace_id = await _signup_and_login(client, "owner-ai@example.com", "OwnerAI Co")
    connection_id = await _create_connection(client, owner_token, workspace_id, target_db_credentials)
    analysis_id = await _analyze(client, owner_token, workspace_id, connection_id, "SELECT * FROM users")

    await client.post(
        f"/api/v1/workspaces/{workspace_id}/members",
        json={"email": "owner-ai@example.com", "role": "VIEWER"},
        headers={"Authorization": f"Bearer {owner_token}"},
    )
    viewer_token, _ = await _signup_and_login(client, "viewer-ai@example.com", "ViewerAI Co")
    await client.post(
        f"/api/v1/workspaces/{workspace_id}/members",
        json={"email": "viewer-ai@example.com", "role": "VIEWER"},
        headers={"Authorization": f"Bearer {owner_token}"},
    )

    response = await client.post(
        f"/api/v1/workspaces/{workspace_id}/databases/{connection_id}/analyses/{analysis_id}/recommendations",
        headers={"Authorization": f"Bearer {viewer_token}"},
    )
    assert response.status_code == 403


async def test_benchmark_rewrite_runs_real_explain(client: AsyncClient, target_db_credentials):
    token, workspace_id = await _signup_and_login(client, "ai4@example.com", "AI4 Co")
    connection_id = await _create_connection(client, token, workspace_id, target_db_credentials)
    analysis_id = await _analyze(
        client, token, workspace_id, connection_id, "SELECT * FROM users WHERE full_name = 'nobody'"
    )

    with patch("app.services.optimization_service.llm_client.get_recommendation", new=AsyncMock(return_value=_fake_recommendation())):
        rec_response = await client.post(
            f"/api/v1/workspaces/{workspace_id}/databases/{connection_id}/analyses/{analysis_id}/recommendations",
            headers={"Authorization": f"Bearer {token}"},
        )
    recommendation = rec_response.json()

    response = await client.post(
        f"/api/v1/workspaces/{workspace_id}/databases/{connection_id}/analyses/{analysis_id}"
        f"/recommendations/{recommendation['id']}/benchmark/rewrite",
        json={"optimized_sql": recommendation["optimized_sql"]},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert response.status_code == 201
    body = response.json()
    assert body["kind"] == "rewrite"
    assert body["before_execution_time_ms"] is not None
    assert body["after_execution_time_ms"] is not None
    assert body["before_plan_json"]["Node Type"]
    assert body["after_plan_json"]["Node Type"]


async def test_apply_index_requires_approval(client: AsyncClient, target_db_credentials):
    token, workspace_id = await _signup_and_login(client, "ai5@example.com", "AI5 Co")
    connection_id = await _create_connection(client, token, workspace_id, target_db_credentials)
    analysis_id = await _analyze(
        client, token, workspace_id, connection_id, "SELECT * FROM users WHERE full_name = 'nobody'"
    )

    with patch("app.services.optimization_service.llm_client.get_recommendation", new=AsyncMock(return_value=_fake_recommendation())):
        rec_response = await client.post(
            f"/api/v1/workspaces/{workspace_id}/databases/{connection_id}/analyses/{analysis_id}/recommendations",
            headers={"Authorization": f"Bearer {token}"},
        )
    recommendation = rec_response.json()
    index_sql = recommendation["index_recommendations"][0]["create_index_sql"]

    response = await client.post(
        f"/api/v1/workspaces/{workspace_id}/databases/{connection_id}/analyses/{analysis_id}"
        f"/recommendations/{recommendation['id']}/benchmark/apply-index",
        json={"create_index_sql": index_sql, "approved": False},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert response.status_code == 400


async def test_apply_index_requires_admin_role(client: AsyncClient, target_db_credentials):
    owner_token, workspace_id = await _signup_and_login(client, "owner-ai2@example.com", "OwnerAI2 Co")
    connection_id = await _create_connection(client, owner_token, workspace_id, target_db_credentials)
    analysis_id = await _analyze(client, owner_token, workspace_id, connection_id, "SELECT * FROM users")

    with patch("app.services.optimization_service.llm_client.get_recommendation", new=AsyncMock(return_value=_fake_recommendation())):
        rec_response = await client.post(
            f"/api/v1/workspaces/{workspace_id}/databases/{connection_id}/analyses/{analysis_id}/recommendations",
            headers={"Authorization": f"Bearer {owner_token}"},
        )
    recommendation = rec_response.json()

    await client.post(
        f"/api/v1/workspaces/{workspace_id}/members",
        json={"email": "developer-ai@example.com", "role": "DEVELOPER"},
        headers={"Authorization": f"Bearer {owner_token}"},
    )
    dev_token, _ = await _signup_and_login(client, "developer-ai@example.com", "DevAI Co")
    await client.post(
        f"/api/v1/workspaces/{workspace_id}/members",
        json={"email": "developer-ai@example.com", "role": "DEVELOPER"},
        headers={"Authorization": f"Bearer {owner_token}"},
    )

    index_sql = recommendation["index_recommendations"][0]["create_index_sql"]
    response = await client.post(
        f"/api/v1/workspaces/{workspace_id}/databases/{connection_id}/analyses/{analysis_id}"
        f"/recommendations/{recommendation['id']}/benchmark/apply-index",
        json={"create_index_sql": index_sql, "approved": True},
        headers={"Authorization": f"Bearer {dev_token}"},
    )
    assert response.status_code == 403


async def test_apply_index_creates_real_index_and_benchmarks(client: AsyncClient, target_db_credentials):
    token, workspace_id = await _signup_and_login(client, "ai6@example.com", "AI6 Co")
    connection_id = await _create_connection(client, token, workspace_id, target_db_credentials)
    analysis_id = await _analyze(
        client, token, workspace_id, connection_id, "SELECT * FROM users WHERE full_name = 'nobody'"
    )

    with patch("app.services.optimization_service.llm_client.get_recommendation", new=AsyncMock(return_value=_fake_recommendation())):
        rec_response = await client.post(
            f"/api/v1/workspaces/{workspace_id}/databases/{connection_id}/analyses/{analysis_id}/recommendations",
            headers={"Authorization": f"Bearer {token}"},
        )
    recommendation = rec_response.json()
    index_sql = recommendation["index_recommendations"][0]["create_index_sql"]

    response = await client.post(
        f"/api/v1/workspaces/{workspace_id}/databases/{connection_id}/analyses/{analysis_id}"
        f"/recommendations/{recommendation['id']}/benchmark/apply-index",
        json={"create_index_sql": index_sql, "approved": True},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert response.status_code == 201
    body = response.json()
    assert body["kind"] == "index"
    assert body["applied_sql"] == index_sql
    assert body["rollback_sql"] == "DROP INDEX IF EXISTS idx_users_full_name_test"
    assert body["before_execution_time_ms"] is not None
    assert body["after_execution_time_ms"] is not None

    # Reject an index statement that wasn't part of the reviewed recommendation.
    rejected = await client.post(
        f"/api/v1/workspaces/{workspace_id}/databases/{connection_id}/analyses/{analysis_id}"
        f"/recommendations/{recommendation['id']}/benchmark/apply-index",
        json={"create_index_sql": "CREATE INDEX evil ON users (email)", "approved": True},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert rejected.status_code == 400
