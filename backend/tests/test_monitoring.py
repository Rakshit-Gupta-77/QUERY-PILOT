import uuid
from datetime import datetime, timezone

import pytest
from httpx import AsyncClient

from app.models.query_intelligence import QueryMetric
from app.services.monitoring_service import check_for_regression


def _metric(*, calls: int, total_ms: float, collected_at) -> QueryMetric:
    return QueryMetric(
        id=uuid.uuid4(),
        fingerprint_id=uuid.uuid4(),
        calls=calls,
        total_exec_time_ms=total_ms,
        mean_exec_time_ms=total_ms / calls if calls else 0,
        min_exec_time_ms=0,
        max_exec_time_ms=0,
        rows=0,
        shared_blks_hit=0,
        shared_blks_read=0,
        collected_at=collected_at,
    )


def test_check_for_regression_detects_real_slowdown():
    # Baseline window: 100 calls, 10ms avg (1000ms total). Current window: 100
    # calls, 40ms avg (4000ms total) — a genuine 4x incremental slowdown, only
    # visible through the delta, not the cumulative mean.
    now = datetime.now(timezone.utc)
    metrics_desc = [
        _metric(calls=1300, total_ms=1_000_000 + 1000 + 4000, collected_at=now),
        _metric(calls=1200, total_ms=1_000_000 + 1000, collected_at=now),
        _metric(calls=1100, total_ms=1_000_000, collected_at=now),
    ]
    result = check_for_regression(metrics_desc)
    assert result is not None
    assert result.baseline_mean_ms == pytest.approx(10.0)
    assert result.current_mean_ms == pytest.approx(40.0)
    assert result.increase_pct == pytest.approx(300.0, abs=1)
    assert result.severity == "CRITICAL"


def test_check_for_regression_ignores_stable_latency():
    now = datetime.now(timezone.utc)
    metrics_desc = [
        _metric(calls=1300, total_ms=13_000, collected_at=now),
        _metric(calls=1200, total_ms=12_000, collected_at=now),
        _metric(calls=1100, total_ms=11_000, collected_at=now),
    ]
    assert check_for_regression(metrics_desc) is None


def test_check_for_regression_needs_at_least_three_snapshots():
    now = datetime.now(timezone.utc)
    assert check_for_regression([_metric(calls=100, total_ms=1000, collected_at=now)]) is None
    assert (
        check_for_regression(
            [_metric(calls=200, total_ms=8000, collected_at=now), _metric(calls=100, total_ms=1000, collected_at=now)]
        )
        is None
    )


def test_check_for_regression_ignores_low_traffic_windows():
    # Only 2 incremental calls between snapshots — below MIN_INCREMENTAL_CALLS,
    # too little traffic to draw a conclusion from even if the delta looks huge.
    now = datetime.now(timezone.utc)
    metrics_desc = [
        _metric(calls=102, total_ms=1000 + 400, collected_at=now),
        _metric(calls=101, total_ms=1000 + 10, collected_at=now),
        _metric(calls=100, total_ms=1000, collected_at=now),
    ]
    assert check_for_regression(metrics_desc) is None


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


@pytest.mark.asyncio
async def test_health_score_neutral_with_no_data(client: AsyncClient, target_db_credentials):
    token, workspace_id = await _signup_and_login(client, "health1@example.com", "Health1 Co")
    connection_id = await _create_connection(client, token, workspace_id, target_db_credentials)

    response = await client.get(
        f"/api/v1/workspaces/{workspace_id}/databases/{connection_id}/health-score",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["overall"] == 100
    assert all(cat["score"] == 100 for cat in body["categories"].values())


@pytest.mark.asyncio
async def test_health_score_reflects_real_findings_and_schema(client: AsyncClient, target_db_credentials):
    token, workspace_id = await _signup_and_login(client, "health2@example.com", "Health2 Co")
    connection_id = await _create_connection(client, token, workspace_id, target_db_credentials)

    await client.post(
        f"/api/v1/workspaces/{workspace_id}/databases/{connection_id}/test",
        headers={"Authorization": f"Bearer {token}"},
    )
    await client.post(
        f"/api/v1/workspaces/{workspace_id}/databases/{connection_id}/discover",
        headers={"Authorization": f"Bearer {token}"},
    )
    await client.post(
        f"/api/v1/workspaces/{workspace_id}/databases/{connection_id}/analyze",
        json={"sql": "SELECT * FROM users"},
        headers={"Authorization": f"Bearer {token}"},
    )

    response = await client.get(
        f"/api/v1/workspaces/{workspace_id}/databases/{connection_id}/health-score",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert response.status_code == 200
    body = response.json()
    # SELECT * FROM users has zero findings on our own tiny schema (no seq-scan
    # threshold hit) other than possibly select_star — reliability reflects that.
    assert 0 <= body["categories"]["query_reliability"]["score"] <= 100
    assert "analyzed" in body["categories"]["plan_stability"]["explanation"]


@pytest.mark.asyncio
async def test_alerts_list_and_mark_read(client: AsyncClient, db_session):
    from app.models.monitoring import Alert

    token, workspace_id = await _signup_and_login(client, "alerts1@example.com", "Alerts1 Co")

    alert = Alert(
        workspace_id=uuid.UUID(workspace_id),
        connection_id=None,
        alert_type="REGRESSION",
        severity="HIGH",
        title="Test alert",
        message="Something slowed down.",
    )
    db_session.add(alert)
    await db_session.commit()

    listed = await client.get(f"/api/v1/workspaces/{workspace_id}/alerts", headers={"Authorization": f"Bearer {token}"})
    assert listed.status_code == 200
    alerts = listed.json()
    assert len(alerts) == 1
    assert alerts[0]["is_read"] is False

    marked = await client.post(
        f"/api/v1/workspaces/{workspace_id}/alerts/{alerts[0]['id']}/read",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert marked.status_code == 200
    assert marked.json()["is_read"] is True

    unread = await client.get(
        f"/api/v1/workspaces/{workspace_id}/alerts?unread_only=true", headers={"Authorization": f"Bearer {token}"}
    )
    assert unread.json() == []


@pytest.mark.asyncio
async def test_connection_failure_creates_alert_only_after_previously_healthy(
    client: AsyncClient, target_db_credentials, db_session
):
    from sqlalchemy import select

    from app.models.database_connection import DatabaseConnection

    token, workspace_id = await _signup_and_login(client, "alerts2@example.com", "Alerts2 Co")
    connection_id = await _create_connection(client, token, workspace_id, target_db_credentials)

    # First test succeeds — no alert yet, since it was never healthy before this.
    first_test = await client.post(
        f"/api/v1/workspaces/{workspace_id}/databases/{connection_id}/test",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert first_test.json()["success"] is True

    no_alerts = await client.get(f"/api/v1/workspaces/{workspace_id}/alerts", headers={"Authorization": f"Bearer {token}"})
    assert no_alerts.json() == []

    # Simulate the credentials no longer working (e.g. rotated on the server
    # side) — re-encrypt a wrong-but-valid password rather than corrupting the
    # ciphertext itself, which would fail Fernet decryption instead of auth.
    from app.core.security import encrypt_secret

    result = await db_session.execute(select(DatabaseConnection).where(DatabaseConnection.id == uuid.UUID(connection_id)))
    connection = result.scalar_one()
    connection.encrypted_password = encrypt_secret("definitely-wrong-password")
    await db_session.commit()

    second_test = await client.post(
        f"/api/v1/workspaces/{workspace_id}/databases/{connection_id}/test",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert second_test.json()["success"] is False

    alerts_after = await client.get(f"/api/v1/workspaces/{workspace_id}/alerts", headers={"Authorization": f"Bearer {token}"})
    alerts = alerts_after.json()
    assert len(alerts) == 1
    assert alerts[0]["alert_type"] == "CONNECTION_FAILURE"
