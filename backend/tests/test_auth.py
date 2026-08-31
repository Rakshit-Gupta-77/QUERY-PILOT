import pytest
from httpx import AsyncClient

pytestmark = pytest.mark.asyncio

SIGNUP_PAYLOAD = {
    "email": "founder@example.com",
    "password": "Sup3rSecret1",
    "full_name": "Ada Founder",
    "workspace_name": "Acme Corp",
}


async def test_signup_creates_user_and_trial_workspace(client: AsyncClient):
    response = await client.post("/api/v1/auth/signup", json=SIGNUP_PAYLOAD)
    assert response.status_code == 201
    body = response.json()
    assert body["email"] == SIGNUP_PAYLOAD["email"]
    assert body["email_verified"] is False

    login = await client.post(
        "/api/v1/auth/login", json={"email": SIGNUP_PAYLOAD["email"], "password": SIGNUP_PAYLOAD["password"]}
    )
    assert login.status_code == 200
    token = login.json()["access_token"]

    workspaces = await client.get("/api/v1/workspaces", headers={"Authorization": f"Bearer {token}"})
    assert workspaces.status_code == 200
    data = workspaces.json()
    assert len(data) == 1
    assert data[0]["role"] == "OWNER"
    assert data[0]["subscription"]["status"] == "TRIALING"
    assert data[0]["subscription"]["plan"]["key"] == "trial"


async def test_signup_rejects_duplicate_email(client: AsyncClient):
    first = await client.post("/api/v1/auth/signup", json=SIGNUP_PAYLOAD)
    assert first.status_code == 201

    second = await client.post("/api/v1/auth/signup", json=SIGNUP_PAYLOAD)
    assert second.status_code == 409


async def test_signup_rejects_weak_password(client: AsyncClient):
    payload = {**SIGNUP_PAYLOAD, "password": "onlyletters"}
    response = await client.post("/api/v1/auth/signup", json=payload)
    assert response.status_code == 422


async def test_login_rejects_wrong_password(client: AsyncClient):
    await client.post("/api/v1/auth/signup", json=SIGNUP_PAYLOAD)
    response = await client.post(
        "/api/v1/auth/login", json={"email": SIGNUP_PAYLOAD["email"], "password": "wrong-password"}
    )
    assert response.status_code == 401


async def test_protected_route_requires_authentication(client: AsyncClient):
    response = await client.get("/api/v1/workspaces")
    assert response.status_code == 401


async def test_refresh_rotates_token_and_revokes_old_one(client: AsyncClient):
    await client.post("/api/v1/auth/signup", json=SIGNUP_PAYLOAD)
    login = await client.post(
        "/api/v1/auth/login", json={"email": SIGNUP_PAYLOAD["email"], "password": SIGNUP_PAYLOAD["password"]}
    )
    refresh_token = login.json()["refresh_token"]

    refreshed = await client.post("/api/v1/auth/refresh", json={"refresh_token": refresh_token})
    assert refreshed.status_code == 200
    assert refreshed.json()["refresh_token"] != refresh_token

    reused = await client.post("/api/v1/auth/refresh", json={"refresh_token": refresh_token})
    assert reused.status_code == 401


async def test_email_verification_flow(client: AsyncClient, db_session):
    from app.core.security import create_email_verification_token
    from app.repositories.user_repository import UserRepository

    await client.post("/api/v1/auth/signup", json=SIGNUP_PAYLOAD)
    user = await UserRepository(db_session).get_by_email(SIGNUP_PAYLOAD["email"])
    assert user.email_verified is False

    token = create_email_verification_token(str(user.id))
    response = await client.post("/api/v1/auth/verify-email", json={"token": token})
    assert response.status_code == 200
    assert response.json()["email_verified"] is True


async def test_password_reset_flow(client: AsyncClient, db_session):
    from app.core.security import create_password_reset_token
    from app.repositories.user_repository import UserRepository

    await client.post("/api/v1/auth/signup", json=SIGNUP_PAYLOAD)
    user = await UserRepository(db_session).get_by_email(SIGNUP_PAYLOAD["email"])

    token = create_password_reset_token(str(user.id))
    reset = await client.post("/api/v1/auth/reset-password", json={"token": token, "new_password": "BrandNewPass1"})
    assert reset.status_code == 204

    old_login = await client.post(
        "/api/v1/auth/login", json={"email": SIGNUP_PAYLOAD["email"], "password": SIGNUP_PAYLOAD["password"]}
    )
    assert old_login.status_code == 401

    new_login = await client.post(
        "/api/v1/auth/login", json={"email": SIGNUP_PAYLOAD["email"], "password": "BrandNewPass1"}
    )
    assert new_login.status_code == 200


async def test_forgot_password_does_not_leak_account_existence(client: AsyncClient):
    response = await client.post("/api/v1/auth/forgot-password", json={"email": "nobody@example.com"})
    assert response.status_code == 204
