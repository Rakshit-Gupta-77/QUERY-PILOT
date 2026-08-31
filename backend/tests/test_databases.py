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


def _connection_payload(creds: dict, *, password: str | None = None, database_name: str = "querypilot_test") -> dict:
    return {
        "name": "Test Postgres",
        "host": creds["host"],
        "port": creds["port"],
        "database_name": database_name,
        "username": creds["username"],
        "password": password if password is not None else creds["password"],
        "ssl_mode": "prefer",
    }


async def test_viewer_cannot_create_connection(client: AsyncClient, target_db_credentials):
    owner_token, workspace_id = await _signup_and_login(client, "owner@example.com", "Owner Co")
    await client.post(
        f"/api/v1/workspaces/{workspace_id}/members",
        json={"email": "owner@example.com", "role": "VIEWER"},
        headers={"Authorization": f"Bearer {owner_token}"},
    )
    viewer_token, _ = await _signup_and_login(client, "viewer@example.com", "Viewer Co")
    await client.post(
        f"/api/v1/workspaces/{workspace_id}/members",
        json={"email": "viewer@example.com", "role": "VIEWER"},
        headers={"Authorization": f"Bearer {owner_token}"},
    )

    response = await client.post(
        f"/api/v1/workspaces/{workspace_id}/databases",
        json=_connection_payload(target_db_credentials),
        headers={"Authorization": f"Bearer {viewer_token}"},
    )
    assert response.status_code == 403


async def test_create_connection_never_returns_password(client: AsyncClient, target_db_credentials):
    token, workspace_id = await _signup_and_login(client, "owner2@example.com", "Owner2 Co")
    response = await client.post(
        f"/api/v1/workspaces/{workspace_id}/databases",
        json=_connection_payload(target_db_credentials),
        headers={"Authorization": f"Bearer {token}"},
    )
    assert response.status_code == 201
    body = response.json()
    assert "password" not in body
    assert "encrypted_password" not in body
    assert body["last_test_status"] == "NEVER_TESTED"


async def test_connection_success_updates_status(client: AsyncClient, target_db_credentials):
    token, workspace_id = await _signup_and_login(client, "owner3@example.com", "Owner3 Co")
    create = await client.post(
        f"/api/v1/workspaces/{workspace_id}/databases",
        json=_connection_payload(target_db_credentials),
        headers={"Authorization": f"Bearer {token}"},
    )
    connection_id = create.json()["id"]

    response = await client.post(
        f"/api/v1/workspaces/{workspace_id}/databases/{connection_id}/test",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["success"] is True
    assert body["postgres_version"]
    assert isinstance(body["pg_stat_statements_available"], bool)

    listed = await client.get(f"/api/v1/workspaces/{workspace_id}/databases", headers={"Authorization": f"Bearer {token}"})
    assert listed.json()[0]["last_test_status"] == "SUCCESS"


async def test_connection_failure_wrong_password(client: AsyncClient, target_db_credentials):
    token, workspace_id = await _signup_and_login(client, "owner4@example.com", "Owner4 Co")
    create = await client.post(
        f"/api/v1/workspaces/{workspace_id}/databases",
        json=_connection_payload(target_db_credentials, password="definitely-wrong-password"),
        headers={"Authorization": f"Bearer {token}"},
    )
    connection_id = create.json()["id"]

    response = await client.post(
        f"/api/v1/workspaces/{workspace_id}/databases/{connection_id}/test",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["success"] is False
    assert body["error"]


async def test_discover_requires_successful_test_first(client: AsyncClient, target_db_credentials):
    token, workspace_id = await _signup_and_login(client, "owner5@example.com", "Owner5 Co")
    create = await client.post(
        f"/api/v1/workspaces/{workspace_id}/databases",
        json=_connection_payload(target_db_credentials),
        headers={"Authorization": f"Bearer {token}"},
    )
    connection_id = create.json()["id"]

    response = await client.post(
        f"/api/v1/workspaces/{workspace_id}/databases/{connection_id}/discover",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert response.status_code == 400


async def test_discover_populates_schema(client: AsyncClient, target_db_credentials):
    token, workspace_id = await _signup_and_login(client, "owner6@example.com", "Owner6 Co")
    create = await client.post(
        f"/api/v1/workspaces/{workspace_id}/databases",
        json=_connection_payload(target_db_credentials),
        headers={"Authorization": f"Bearer {token}"},
    )
    connection_id = create.json()["id"]

    await client.post(
        f"/api/v1/workspaces/{workspace_id}/databases/{connection_id}/test",
        headers={"Authorization": f"Bearer {token}"},
    )
    discover = await client.post(
        f"/api/v1/workspaces/{workspace_id}/databases/{connection_id}/discover",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert discover.status_code == 200
    assert discover.json()["table_count"] > 0

    schema = await client.get(
        f"/api/v1/workspaces/{workspace_id}/databases/{connection_id}/schema",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert schema.status_code == 200
    tables = {t["table_name"]: t for t in schema.json()}
    assert "users" in tables
    users_table = tables["users"]
    column_names = {c["column_name"] for c in users_table["columns"]}
    assert "email" in column_names
    assert any(c["is_primary_key"] for c in users_table["columns"])


async def test_database_limit_enforced_by_plan(client: AsyncClient, target_db_credentials):
    token, workspace_id = await _signup_and_login(client, "owner7@example.com", "Owner7 Co")
    # Trial plan allows 2 databases.
    for _ in range(2):
        response = await client.post(
            f"/api/v1/workspaces/{workspace_id}/databases",
            json=_connection_payload(target_db_credentials),
            headers={"Authorization": f"Bearer {token}"},
        )
        assert response.status_code == 201

    third = await client.post(
        f"/api/v1/workspaces/{workspace_id}/databases",
        json=_connection_payload(target_db_credentials),
        headers={"Authorization": f"Bearer {token}"},
    )
    assert third.status_code == 402


async def test_cross_workspace_connection_access_denied(client: AsyncClient, target_db_credentials):
    token_a, workspace_a = await _signup_and_login(client, "a2@example.com", "Workspace A2")
    token_b, _ = await _signup_and_login(client, "b2@example.com", "Workspace B2")

    create = await client.post(
        f"/api/v1/workspaces/{workspace_a}/databases",
        json=_connection_payload(target_db_credentials),
        headers={"Authorization": f"Bearer {token_a}"},
    )
    connection_id = create.json()["id"]

    response = await client.get(
        f"/api/v1/workspaces/{workspace_a}/databases/{connection_id}/schema",
        headers={"Authorization": f"Bearer {token_b}"},
    )
    assert response.status_code == 404
