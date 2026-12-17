from fastapi.testclient import TestClient

from app.api.v1.endpoints import health as health_endpoint
from app.main import app

client = TestClient(app)


def test_health_endpoint_returns_ok() -> None:
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "ok"
    assert payload["version"] == "0.1.0"


def test_readiness_returns_200_when_dependencies_are_up(monkeypatch) -> None:
    monkeypatch.setattr(health_endpoint, "check_postgres_connection", lambda: (True, "connected"))
    monkeypatch.setattr(health_endpoint, "check_redis_connection", lambda: (True, "connected"))

    response = client.get("/api/v1/health/ready")
    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "ready"
    assert payload["checks"]["postgres"]["status"] == "up"
    assert payload["checks"]["redis"]["status"] == "up"


def test_readiness_returns_503_when_postgres_is_down(monkeypatch) -> None:
    monkeypatch.setattr(
        health_endpoint, "check_postgres_connection", lambda: (False, "connection refused")
    )
    monkeypatch.setattr(health_endpoint, "check_redis_connection", lambda: (True, "connected"))

    response = client.get("/api/v1/health/ready")
    assert response.status_code == 503
    payload = response.json()
    assert payload["status"] == "degraded"
    assert payload["checks"]["postgres"]["status"] == "down"
    assert payload["checks"]["redis"]["status"] == "up"


def test_readiness_returns_503_when_redis_is_down(monkeypatch) -> None:
    monkeypatch.setattr(health_endpoint, "check_postgres_connection", lambda: (True, "connected"))
    monkeypatch.setattr(
        health_endpoint, "check_redis_connection", lambda: (False, "connection refused")
    )

    response = client.get("/api/v1/health/ready")
    assert response.status_code == 503
    payload = response.json()
    assert payload["status"] == "degraded"
    assert payload["checks"]["postgres"]["status"] == "up"
    assert payload["checks"]["redis"]["status"] == "down"


def test_openapi_docs_are_available() -> None:
    docs_response = client.get("/docs")
    openapi_response = client.get("/openapi.json")
    assert docs_response.status_code == 200
    assert openapi_response.status_code == 200
