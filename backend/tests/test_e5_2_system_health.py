from fastapi.testclient import TestClient

from app.core.config import settings


def _login(client: TestClient, email: str, password: str) -> None:
    res = client.post(
        "/api/v1/auth/login", json={"email": email, "password": password}
    )
    assert res.status_code == 200


def test_admin_system_health_access_and_payload(client: TestClient) -> None:
    # 1. Unauthenticated rejected
    unauth = client.get("/api/v1/admin/system-health")
    assert unauth.status_code == 401

    # 2. Parent rejected
    _login(client, "parent1@ps10-demo.example", settings.SEED_PARENT_PASSWORD)
    forbidden = client.get("/api/v1/admin/system-health")
    assert forbidden.status_code == 403

    # 3. Admin allowed
    _login(client, "admin@ps10-demo.example", settings.SEED_ADMIN_PASSWORD)
    res = client.get("/api/v1/admin/system-health")
    assert res.status_code == 200
    body = res.json()
    assert "checked_at" in body
    keys = {s["key"] for s in body["services"]}
    assert {
        "backend_api",
        "postgres",
        "redis",
        "ai_model",
        "gps_simulator",
        "background_worker",
    }.issubset(keys)
    for svc in body["services"]:
        assert svc["status"] in {"Healthy", "Idle", "Degraded", "Unavailable", "Unknown"}
        assert "password" not in svc["detail"].lower()
