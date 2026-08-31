import time
import uuid
from unittest.mock import AsyncMock, patch
from urllib.parse import parse_qs, urlparse

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from httpx import AsyncClient

from app.core.config import settings
from app.core.security import TokenType, create_github_install_state_token, decode_token
from app.models.github_connection import GitHubConnection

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


def _rsa_private_key_pem() -> str:
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    return key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.TraditionalOpenSSL,
        encryption_algorithm=serialization.NoEncryption(),
    ).decode()


GITHUB_APP_CONFIGURED = patch.multiple(
    settings, github_app_id="12345", github_app_slug="querypilot-test-app", github_private_key=_rsa_private_key_pem()
)


async def test_connect_requires_github_configured(client: AsyncClient):
    token, workspace_id = await _signup_and_login(client, "gh1@example.com", "GH1 Co")

    with patch.object(settings, "github_app_id", ""):
        response = await client.get(
            f"/api/v1/workspaces/{workspace_id}/github/connect", headers={"Authorization": f"Bearer {token}"}
        )
    assert response.status_code == 503


async def test_connect_returns_install_url_with_valid_state(client: AsyncClient):
    token, workspace_id = await _signup_and_login(client, "gh2@example.com", "GH2 Co")

    with GITHUB_APP_CONFIGURED:
        response = await client.get(
            f"/api/v1/workspaces/{workspace_id}/github/connect", headers={"Authorization": f"Bearer {token}"}
        )
    assert response.status_code == 200
    install_url = response.json()["install_url"]
    assert install_url.startswith("https://github.com/apps/querypilot-test-app/installations/new?state=")

    state = parse_qs(urlparse(install_url).query)["state"][0]
    payload = decode_token(state, TokenType.GITHUB_INSTALL_STATE)
    assert payload["workspace_id"] == workspace_id


async def test_connect_requires_admin_role(client: AsyncClient):
    owner_token, workspace_id = await _signup_and_login(client, "gh3-owner@example.com", "GH3 Co")
    await client.post(
        f"/api/v1/workspaces/{workspace_id}/members",
        json={"email": "gh3-owner@example.com", "role": "DEVELOPER"},
        headers={"Authorization": f"Bearer {owner_token}"},
    )
    dev_token, _ = await _signup_and_login(client, "gh3-dev@example.com", "Dev3 Co")
    await client.post(
        f"/api/v1/workspaces/{workspace_id}/members",
        json={"email": "gh3-dev@example.com", "role": "DEVELOPER"},
        headers={"Authorization": f"Bearer {owner_token}"},
    )

    with GITHUB_APP_CONFIGURED:
        response = await client.get(
            f"/api/v1/workspaces/{workspace_id}/github/connect", headers={"Authorization": f"Bearer {dev_token}"}
        )
    assert response.status_code == 403


async def test_get_connection_returns_null_when_not_connected(client: AsyncClient):
    token, workspace_id = await _signup_and_login(client, "gh4@example.com", "GH4 Co")

    response = await client.get(f"/api/v1/workspaces/{workspace_id}/github", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 200
    assert response.json() is None


async def test_install_callback_rejects_invalid_state(client: AsyncClient):
    response = await client.get(
        "/api/v1/github/callback", params={"installation_id": 999, "state": "not-a-real-token"}
    )
    assert response.status_code == 302
    location = response.headers["location"]
    assert "connected=error" in location


async def test_install_callback_success_creates_connection(client: AsyncClient):
    token, workspace_id = await _signup_and_login(client, "gh5@example.com", "GH5 Co")

    # Derive the user id from the access token itself rather than adding a /me endpoint.
    import jwt as pyjwt

    user_id = pyjwt.decode(token, options={"verify_signature": False})["sub"]

    state = create_github_install_state_token(user_id, workspace_id)

    fake_installation = {"account": {"login": "acme-corp", "type": "Organization"}}
    with patch(
        "app.services.github.connection_service.app_client.get_installation",
        new=AsyncMock(return_value=fake_installation),
    ):
        response = await client.get(
            "/api/v1/github/callback", params={"installation_id": 555, "state": state}, follow_redirects=False
        )
    assert response.status_code == 302
    assert "connected=success" in response.headers["location"]

    connection = await client.get(f"/api/v1/workspaces/{workspace_id}/github", headers={"Authorization": f"Bearer {token}"})
    body = connection.json()
    assert body["installation_id"] == 555
    assert body["account_login"] == "acme-corp"
    assert body["account_type"] == "Organization"


async def _create_connection_row(db_session, workspace_id: str, user_id: str, installation_id: int = 777) -> None:
    connection = GitHubConnection(
        workspace_id=uuid.UUID(workspace_id),
        installation_id=installation_id,
        account_login="acme-corp",
        account_type="Organization",
        connected_by_user_id=uuid.UUID(user_id),
    )
    db_session.add(connection)
    await db_session.commit()


async def test_list_repositories_requires_connection(client: AsyncClient):
    token, workspace_id = await _signup_and_login(client, "gh6@example.com", "GH6 Co")

    response = await client.get(
        f"/api/v1/workspaces/{workspace_id}/github/repositories", headers={"Authorization": f"Bearer {token}"}
    )
    assert response.status_code == 404


async def test_list_repositories_success(client: AsyncClient, db_session):
    import jwt as pyjwt

    token, workspace_id = await _signup_and_login(client, "gh7@example.com", "GH7 Co")
    user_id = pyjwt.decode(token, options={"verify_signature": False})["sub"]
    await _create_connection_row(db_session, workspace_id, user_id)

    fake_repos = [{"id": 1, "full_name": "acme-corp/widgets", "private": True, "default_branch": "main"}]
    with patch(
        "app.services.github.connection_service.app_client.create_installation_token",
        new=AsyncMock(return_value="ghs_faketoken"),
    ), patch(
        "app.services.github.connection_service.app_client.list_installation_repositories",
        new=AsyncMock(return_value=fake_repos),
    ):
        response = await client.get(
            f"/api/v1/workspaces/{workspace_id}/github/repositories", headers={"Authorization": f"Bearer {token}"}
        )
    assert response.status_code == 200
    body = response.json()
    assert body == [{"id": 1, "full_name": "acme-corp/widgets", "private": True, "default_branch": "main"}]


async def test_review_repository_returns_findings(client: AsyncClient, db_session):
    import jwt as pyjwt

    token, workspace_id = await _signup_and_login(client, "gh8@example.com", "GH8 Co")
    user_id = pyjwt.decode(token, options={"verify_signature": False})["sub"]
    await _create_connection_row(db_session, workspace_id, user_id)

    fake_repos = [{"id": 1, "full_name": "acme-corp/widgets", "private": True, "default_branch": "main"}]
    fake_tree = [{"path": "migrations/0001_init.sql", "type": "blob"}, {"path": "README.md", "type": "blob"}]

    with patch(
        "app.services.github.connection_service.app_client.create_installation_token",
        new=AsyncMock(return_value="ghs_faketoken"),
    ), patch(
        "app.services.github.connection_service.app_client.list_installation_repositories",
        new=AsyncMock(return_value=fake_repos),
    ), patch(
        "app.services.github.app_client.get_repo_tree", new=AsyncMock(return_value=fake_tree)
    ), patch(
        "app.services.github.app_client.get_file_content",
        new=AsyncMock(return_value="DELETE FROM users; SELECT * FROM orders;"),
    ), patch(
        "app.services.ai.llm_client.settings.gemini_api_key", ""
    ):
        response = await client.post(
            f"/api/v1/workspaces/{workspace_id}/github/repositories/review",
            json={"owner": "acme-corp", "repo": "widgets"},
            headers={"Authorization": f"Bearer {token}"},
        )
    assert response.status_code == 200
    body = response.json()
    assert len(body) == 1
    assert body[0]["path"] == "migrations/0001_init.sql"
    safety_classes = {f["safety_class"] for f in body[0]["findings"]}
    assert "DESTRUCTIVE" in safety_classes
    assert any(f["select_star"] for f in body[0]["findings"])
    assert body[0]["ai_summary"] is None  # Gemini not configured in this test — static findings still returned


async def test_disconnect_removes_connection(client: AsyncClient, db_session):
    import jwt as pyjwt

    token, workspace_id = await _signup_and_login(client, "gh9@example.com", "GH9 Co")
    user_id = pyjwt.decode(token, options={"verify_signature": False})["sub"]
    await _create_connection_row(db_session, workspace_id, user_id)

    with patch(
        "app.services.github.connection_service.app_client.uninstall", new=AsyncMock(return_value=None)
    ):
        response = await client.delete(
            f"/api/v1/workspaces/{workspace_id}/github", headers={"Authorization": f"Bearer {token}"}
        )
    assert response.status_code == 204

    after = await client.get(f"/api/v1/workspaces/{workspace_id}/github", headers={"Authorization": f"Bearer {token}"})
    assert after.json() is None


async def test_disconnect_requires_connection(client: AsyncClient):
    token, workspace_id = await _signup_and_login(client, "gh10@example.com", "GH10 Co")

    response = await client.delete(f"/api/v1/workspaces/{workspace_id}/github", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 404


async def test_analyze_sql_text_flags_unfiltered_delete_and_select_star():
    from app.services.github.repo_review_service import analyze_sql_text

    findings = analyze_sql_text("DELETE FROM users; SELECT * FROM orders WHERE id = 1;")
    by_index = {f.statement_index: f for f in findings}

    assert by_index[0].safety_class == "DESTRUCTIVE"
    assert by_index[1].select_star is True
    assert by_index[1].safety_class == "SAFE_READ"


async def test_analyze_sql_text_ignores_safe_filtered_queries():
    from app.services.github.repo_review_service import analyze_sql_text

    findings = analyze_sql_text("SELECT id, email FROM users WHERE id = 1;")
    assert findings == []


async def test_app_jwt_has_correct_claims_and_verifies_with_public_key():
    import jwt as pyjwt

    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    private_pem = private_key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.TraditionalOpenSSL,
        encryption_algorithm=serialization.NoEncryption(),
    ).decode()
    public_pem = private_key.public_key().public_bytes(
        encoding=serialization.Encoding.PEM, format=serialization.PublicFormat.SubjectPublicKeyInfo
    ).decode()

    from app.services.github import app_client

    with patch.object(settings, "github_app_id", "99999"), patch.object(settings, "github_private_key", private_pem):
        token = app_client._app_jwt()

    decoded = pyjwt.decode(token, public_pem, algorithms=["RS256"])
    now = int(time.time())
    assert decoded["iss"] == "99999"
    assert decoded["iat"] <= now - 55  # ~60s clock-drift buffer per GitHub's documented requirement
    assert now < decoded["exp"] <= now + 10 * 60  # GitHub requires exp no more than 10 minutes out
