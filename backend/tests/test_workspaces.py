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


async def test_viewer_cannot_invite_members(client: AsyncClient):
    owner_token, workspace_id = await _signup_and_login(client, "owner@example.com", "Owner Co")
    viewer_token, _ = await _signup_and_login(client, "viewer@example.com", "Viewer Co")

    add = await client.post(
        f"/api/v1/workspaces/{workspace_id}/members",
        json={"email": "viewer@example.com", "role": "VIEWER"},
        headers={"Authorization": f"Bearer {owner_token}"},
    )
    assert add.status_code == 201
    assert add.json()["role"] == "VIEWER"

    forbidden = await client.post(
        f"/api/v1/workspaces/{workspace_id}/members",
        json={"email": "owner@example.com", "role": "ADMIN"},
        headers={"Authorization": f"Bearer {viewer_token}"},
    )
    assert forbidden.status_code == 403


async def test_cross_workspace_access_is_denied(client: AsyncClient):
    _, workspace_a = await _signup_and_login(client, "a@example.com", "Workspace A")
    token_b, _ = await _signup_and_login(client, "b@example.com", "Workspace B")

    response = await client.get(
        f"/api/v1/workspaces/{workspace_a}/members", headers={"Authorization": f"Bearer {token_b}"}
    )
    assert response.status_code == 404


async def test_cannot_demote_last_owner(client: AsyncClient):
    owner_token, workspace_id = await _signup_and_login(client, "solo-owner@example.com", "Solo Co")

    members = await client.get(
        f"/api/v1/workspaces/{workspace_id}/members", headers={"Authorization": f"Bearer {owner_token}"}
    )
    owner_member_id = members.json()[0]["id"]

    response = await client.patch(
        f"/api/v1/workspaces/{workspace_id}/members/{owner_member_id}",
        json={"role": "ADMIN"},
        headers={"Authorization": f"Bearer {owner_token}"},
    )
    assert response.status_code == 400


async def test_invite_requires_existing_account(client: AsyncClient):
    owner_token, workspace_id = await _signup_and_login(client, "owner2@example.com", "Owner2 Co")

    response = await client.post(
        f"/api/v1/workspaces/{workspace_id}/members",
        json={"email": "ghost@example.com", "role": "VIEWER"},
        headers={"Authorization": f"Bearer {owner_token}"},
    )
    assert response.status_code == 404
