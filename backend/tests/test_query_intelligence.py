import pytest
from httpx import AsyncClient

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


async def test_analyze_flags_select_star(client: AsyncClient, target_db_credentials):
    token, workspace_id = await _signup_and_login(client, "analyst@example.com", "Analyst Co")
    connection_id = await _create_connection(client, token, workspace_id, target_db_credentials)

    response = await client.post(
        f"/api/v1/workspaces/{workspace_id}/databases/{connection_id}/analyze",
        json={"sql": "SELECT * FROM users WHERE email = 'someone@example.com'"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert response.status_code == 201
    body = response.json()
    assert body["executed"] is True
    assert body["safety_class"] == "SAFE_READ"
    assert body["plan_json"]["Node Type"]
    rule_ids = {f["rule_id"] for f in body["findings_json"]}
    assert "select_star" in rule_ids


async def test_analyze_mutating_statement_is_not_executed(client: AsyncClient, target_db_credentials):
    token, workspace_id = await _signup_and_login(client, "analyst2@example.com", "Analyst2 Co")
    connection_id = await _create_connection(client, token, workspace_id, target_db_credentials)

    response = await client.post(
        f"/api/v1/workspaces/{workspace_id}/databases/{connection_id}/analyze",
        json={"sql": "UPDATE users SET full_name = 'x' WHERE id = '00000000-0000-0000-0000-000000000000'"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert response.status_code == 201
    body = response.json()
    assert body["executed"] is False
    assert body["safety_class"] == "MUTATING"


async def test_analyze_rejects_destructive_statement(client: AsyncClient, target_db_credentials):
    token, workspace_id = await _signup_and_login(client, "analyst3@example.com", "Analyst3 Co")
    connection_id = await _create_connection(client, token, workspace_id, target_db_credentials)

    response = await client.post(
        f"/api/v1/workspaces/{workspace_id}/databases/{connection_id}/analyze",
        json={"sql": "DROP TABLE users"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert response.status_code == 400


async def test_analyze_requires_developer_role(client: AsyncClient, target_db_credentials):
    owner_token, workspace_id = await _signup_and_login(client, "owner-qi@example.com", "OwnerQI Co")
    connection_id = await _create_connection(client, owner_token, workspace_id, target_db_credentials)

    await client.post(
        f"/api/v1/workspaces/{workspace_id}/members",
        json={"email": "owner-qi@example.com", "role": "VIEWER"},
        headers={"Authorization": f"Bearer {owner_token}"},
    )
    viewer_token, _ = await _signup_and_login(client, "viewer-qi@example.com", "ViewerQI Co")
    await client.post(
        f"/api/v1/workspaces/{workspace_id}/members",
        json={"email": "viewer-qi@example.com", "role": "VIEWER"},
        headers={"Authorization": f"Bearer {owner_token}"},
    )

    response = await client.post(
        f"/api/v1/workspaces/{workspace_id}/databases/{connection_id}/analyze",
        json={"sql": "SELECT * FROM users"},
        headers={"Authorization": f"Bearer {viewer_token}"},
    )
    assert response.status_code == 403


async def test_list_and_get_analysis(client: AsyncClient, target_db_credentials):
    token, workspace_id = await _signup_and_login(client, "analyst4@example.com", "Analyst4 Co")
    connection_id = await _create_connection(client, token, workspace_id, target_db_credentials)

    created = await client.post(
        f"/api/v1/workspaces/{workspace_id}/databases/{connection_id}/analyze",
        json={"sql": "SELECT * FROM users"},
        headers={"Authorization": f"Bearer {token}"},
    )
    analysis_id = created.json()["id"]

    listed = await client.get(
        f"/api/v1/workspaces/{workspace_id}/databases/{connection_id}/analyses",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert listed.status_code == 200
    assert any(a["id"] == analysis_id for a in listed.json())

    detail = await client.get(
        f"/api/v1/workspaces/{workspace_id}/databases/{connection_id}/analyses/{analysis_id}",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert detail.status_code == 200
    assert detail.json()["raw_sql"] == "SELECT * FROM users"


async def test_collect_stats_requires_pg_stat_statements_detected(client: AsyncClient, target_db_credentials):
    token, workspace_id = await _signup_and_login(client, "stats1@example.com", "Stats1 Co")
    connection_id = await _create_connection(client, token, workspace_id, target_db_credentials)

    # Never tested yet, so pg_stat_statements_available is still False on our record.
    response = await client.post(
        f"/api/v1/workspaces/{workspace_id}/databases/{connection_id}/query-stats/collect",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert response.status_code == 400


async def test_collect_stats_and_rank_by_impact(client: AsyncClient, target_db_credentials):
    token, workspace_id = await _signup_and_login(client, "stats2@example.com", "Stats2 Co")
    connection_id = await _create_connection(client, token, workspace_id, target_db_credentials)

    test_result = await client.post(
        f"/api/v1/workspaces/{workspace_id}/databases/{connection_id}/test",
        headers={"Authorization": f"Bearer {token}"},
    )
    if not test_result.json()["pg_stat_statements_available"]:
        pytest.skip(
            "pg_stat_statements requires shared_preload_libraries, which this Postgres "
            "wasn't started with (see docker-compose.yml's postgres command; CI's service "
            "container can't override Postgres startup flags)."
        )

    # Generate some real (non-EXPLAIN) query activity for pg_stat_statements to
    # have captured — the analyze endpoint always wraps SQL in EXPLAIN, which
    # collect_query_stats deliberately excludes.
    import psycopg

    admin_url = (
        f"postgresql://{target_db_credentials['username']}:{target_db_credentials['password']}"
        f"@{target_db_credentials['host']}:{target_db_credentials['port']}/querypilot_test"
    )
    activity_conn = await psycopg.AsyncConnection.connect(admin_url)
    async with activity_conn.cursor() as cur:
        for _ in range(3):
            await cur.execute("SELECT * FROM users")
    await activity_conn.close()

    collect = await client.post(
        f"/api/v1/workspaces/{workspace_id}/databases/{connection_id}/query-stats/collect",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert collect.status_code == 200
    assert collect.json()["collected_count"] > 0

    stats = await client.get(
        f"/api/v1/workspaces/{workspace_id}/databases/{connection_id}/query-stats",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert stats.status_code == 200
    body = stats.json()
    assert len(body) > 0
    # Ranked by total_exec_time_ms descending.
    totals = [row["total_exec_time_ms"] for row in body]
    assert totals == sorted(totals, reverse=True)
