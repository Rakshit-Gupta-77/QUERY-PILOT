"""Low-level Slack Web API client (spec: secure OAuth, configurable
notification channel, send alerts). Endpoints/response shapes verified
against docs.slack.dev rather than assumed. Slack's Web API always returns
HTTP 200 — success/failure is signaled by the JSON body's "ok" field, never
the status code, so every call here checks that explicitly."""

import httpx

SLACK_API_BASE = "https://slack.com/api"


class SlackNotConfiguredError(Exception):
    pass


class SlackAPIError(Exception):
    pass


def _require_configured(client_id: str, client_secret: str) -> None:
    if not (client_id and client_secret):
        raise SlackNotConfiguredError("Slack integration is not configured for this deployment.")


async def _call(method: str, path: str, *, token: str | None = None, data: dict | None = None) -> dict:
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    async with httpx.AsyncClient(base_url=SLACK_API_BASE, timeout=15.0) as client:
        if method == "GET":
            response = await client.get(path, headers=headers, params=data)
        else:
            response = await client.post(path, headers=headers, data=data)
    body = response.json()
    if not body.get("ok"):
        raise SlackAPIError(f"Slack API {path} failed: {body.get('error', 'unknown_error')}")
    return body


async def exchange_code(*, client_id: str, client_secret: str, code: str, redirect_uri: str) -> dict:
    return await _call(
        "POST",
        "/oauth.v2.access",
        data={"client_id": client_id, "client_secret": client_secret, "code": code, "redirect_uri": redirect_uri},
    )


async def list_channels(bot_token: str) -> list[dict]:
    body = await _call(
        "GET",
        "/conversations.list",
        token=bot_token,
        data={"types": "public_channel,private_channel", "exclude_archived": "true", "limit": 200},
    )
    return body.get("channels", [])


async def post_message(bot_token: str, *, channel_id: str, text: str) -> None:
    await _call("POST", "/chat.postMessage", token=bot_token, data={"channel": channel_id, "text": text})


async def revoke_token(bot_token: str) -> None:
    await _call("GET", "/auth.revoke", token=bot_token)
