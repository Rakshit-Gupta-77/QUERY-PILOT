"""Low-level GitHub App REST client (spec: secure OAuth/App install, minimal
scopes, no long-lived tokens). We never store a GitHub token at rest —
installation access tokens are minted on demand (1-hour lifetime) from the
app's own JWT, which is itself short-lived (max 10 minutes per GitHub's
rules) and signed with the app's private key. Endpoints verified directly
against GitHub's REST API docs (docs.github.com/en/rest) rather than assumed."""

import time

import httpx
import jwt

from app.core.config import settings

GITHUB_API_BASE = "https://api.github.com"
_API_VERSION = "2022-11-28"


class GitHubNotConfiguredError(Exception):
    pass


class GitHubAPIError(Exception):
    pass


def _require_configured() -> None:
    if not (settings.github_app_id and settings.github_private_key and settings.github_app_slug):
        raise GitHubNotConfiguredError("GitHub integration is not configured for this deployment.")


def _private_key() -> str:
    # PEM keys are commonly stored in .env as a single line with literal "\n"
    # escapes; normalize back to real newlines either way.
    return settings.github_private_key.replace("\n", "\n")


def build_install_url(state: str) -> str:
    _require_configured()
    return f"https://github.com/apps/{settings.github_app_slug}/installations/new?state={state}"


def _app_jwt() -> str:
    now = int(time.time())
    payload = {"iat": now - 60, "exp": now + 9 * 60, "iss": settings.github_app_id}
    return jwt.encode(payload, _private_key(), algorithm="RS256")


def _headers(token: str) -> dict:
    return {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": _API_VERSION,
    }


async def _request(method: str, path: str, *, token: str, params: dict | None = None) -> httpx.Response:
    async with httpx.AsyncClient(base_url=GITHUB_API_BASE, timeout=15.0) as client:
        response = await client.request(method, path, headers=_headers(token), params=params)
    if response.status_code >= 400:
        raise GitHubAPIError(f"GitHub API {method} {path} failed ({response.status_code}): {response.text[:300]}")
    return response


async def get_installation(installation_id: int) -> dict:
    _require_configured()
    response = await _request("GET", f"/app/installations/{installation_id}", token=_app_jwt())
    return response.json()


async def create_installation_token(installation_id: int) -> str:
    _require_configured()
    response = await _request("POST", f"/app/installations/{installation_id}/access_tokens", token=_app_jwt())
    return response.json()["token"]


async def uninstall(installation_id: int) -> None:
    _require_configured()
    await _request("DELETE", f"/app/installations/{installation_id}", token=_app_jwt())


async def list_installation_repositories(installation_token: str) -> list[dict]:
    response = await _request("GET", "/installation/repositories", token=installation_token)
    return response.json().get("repositories", [])


async def get_repo_tree(installation_token: str, *, owner: str, repo: str, ref: str) -> list[dict]:
    response = await _request(
        "GET", f"/repos/{owner}/{repo}/git/trees/{ref}", token=installation_token, params={"recursive": "1"}
    )
    return response.json().get("tree", [])


async def get_file_content(installation_token: str, *, owner: str, repo: str, path: str) -> str:
    import base64

    response = await _request("GET", f"/repos/{owner}/{repo}/contents/{path}", token=installation_token)
    body = response.json()
    if body.get("encoding") != "base64":
        raise GitHubAPIError(f"Unexpected content encoding for {path}: {body.get('encoding')}")
    return base64.b64decode(body["content"]).decode("utf-8", errors="replace")
