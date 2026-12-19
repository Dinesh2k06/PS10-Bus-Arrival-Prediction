import os
from collections.abc import Generator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import settings
from app.core.database import get_db
from app.core.seed import seed_database
from app.main import app

TEST_DB_URL = os.environ.get("TEST_DATABASE_URL", "")


@pytest.fixture(scope="session")
def test_engine():
    if not TEST_DB_URL:
        pytest.skip("TEST_DATABASE_URL is not set; skipping PostgreSQL integration tests")
    engine = create_engine(TEST_DB_URL, pool_pre_ping=True)
    yield engine
    engine.dispose()


@pytest.fixture(scope="session")
def seeded_test_db(test_engine) -> None:
    """Seed the isolated test database once per test session (idempotency tested explicitly)."""
    SessionTesting = sessionmaker(autocommit=False, autoflush=False, bind=test_engine)
    with SessionTesting() as db:
        # Ensure clean slate for test DB before seeding
        db.execute(
            text(
                "TRUNCATE TABLE access_logs, deletion_requests, user_sessions, "
                "trip_stops, trips, student_assignments, schedule_stops, schedules, "
                "route_geometry, route_stops, stops, routes, device_credentials, "
                "buses, parent_student_links, students, users, schools CASCADE;"
            )
        )
        db.commit()
        seed_database(db)


@pytest.fixture()
def db_session(test_engine, seeded_test_db) -> Generator[Session, None, None]:
    SessionTesting = sessionmaker(autocommit=False, autoflush=False, bind=test_engine)
    db = SessionTesting()
    try:
        yield db
    finally:
        db.rollback()
        db.close()


@pytest.fixture()
def client(test_engine, seeded_test_db, monkeypatch) -> Generator[TestClient, None, None]:
    from app.api.v1.endpoints import parent as parent_endpoint

    SessionTesting = sessionmaker(autocommit=False, autoflush=False, bind=test_engine)
    monkeypatch.setattr(parent_endpoint, "SessionLocal", SessionTesting)

    def override_get_db() -> Generator[Session, None, None]:
        db = SessionTesting()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


@pytest.fixture(autouse=True)
def reset_env_secrets(monkeypatch) -> None:
    monkeypatch.setattr(settings, "ENVIRONMENT", "test")
    if not settings.JWT_SECRET_KEY:
        monkeypatch.setattr(settings, "JWT_SECRET_KEY", "test_jwt_secret_key_for_pytest_123456")
