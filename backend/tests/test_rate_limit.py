import pytest
from httpx import AsyncClient

from app.core.config import settings

pytestmark = pytest.mark.asyncio


async def test_login_is_rate_limited_per_ip(client_with_real_rate_limiting: AsyncClient):
    payload = {"email": "nobody@example.com", "password": "wrong-password"}

    limit = settings.rate_limit_login_per_minute
    for _ in range(limit):
        response = await client_with_real_rate_limiting.post("/api/v1/auth/login", json=payload)
        assert response.status_code == 401

    throttled = await client_with_real_rate_limiting.post("/api/v1/auth/login", json=payload)
    assert throttled.status_code == 429


async def test_signup_is_rate_limited_per_ip(client_with_real_rate_limiting: AsyncClient):
    limit = settings.rate_limit_signup_per_hour
    for i in range(limit):
        response = await client_with_real_rate_limiting.post(
            "/api/v1/auth/signup",
            json={
                "email": f"user{i}@example.com",
                "password": "Sup3rSecret1",
                "full_name": "Test User",
                "workspace_name": f"Workspace {i}",
            },
        )
        assert response.status_code == 201

    throttled = await client_with_real_rate_limiting.post(
        "/api/v1/auth/signup",
        json={
            "email": "one-too-many@example.com",
            "password": "Sup3rSecret1",
            "full_name": "Test User",
            "workspace_name": "One Too Many",
        },
    )
    assert throttled.status_code == 429
