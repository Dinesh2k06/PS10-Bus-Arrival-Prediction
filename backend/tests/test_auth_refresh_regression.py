from datetime import date, datetime, timedelta, timezone
import uuid

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.v1.endpoints.parent import _check_stream_still_authorised
from app.core.config import settings
from app.core.security import create_access_token
from app.models import GpsRecord, Schedule, Trip, User, UserSession
from app.services.trip_service import create_trip_from_schedule


def _login(client: TestClient, email: str, password: str):
    return client.post("/api/v1/auth/login", json={"email": email, "password": password})


def test_expired_access_token_recovers_via_refresh_for_simulator(
    client: TestClient, db_session: Session
) -> None:
    db_session.query(GpsRecord).delete()
    db_session.query(Trip).delete()
    db_session.commit()

    login_res = _login(client, "admin@ps10-demo.example", settings.SEED_ADMIN_PASSWORD)
    assert login_res.status_code == 200
    user_data = login_res.json()["user"]
    csrf = login_res.json()["csrf_token"]
    refresh_cookie = login_res.cookies.get("ps10_refresh_token")
    assert refresh_cookie

    # Simulate 15-minute access token expiry
    expired_access = create_access_token(
        user_id=user_data["id"],
        role=user_data["role"],
        school_id=user_data["school_id"],
        session_id=str(uuid.uuid4()),
        expires_delta=timedelta(minutes=-1),
    )
    client.cookies.delete("ps10_access_token")
    client.cookies.set("ps10_access_token", expired_access)

    # Simulator polling fails with 401 before refresh
    assert client.get("/api/v1/admin/simulator/buses").status_code == 401

    # Single-flight refresh with valid CSRF rotates tokens
    refresh_res = client.post("/api/v1/auth/refresh", headers={"X-CSRF-Token": csrf})
    assert refresh_res.status_code == 200
    new_csrf = refresh_res.json()["csrf_token"]
    new_refresh = refresh_res.cookies.get("ps10_refresh_token")
    assert new_refresh and new_refresh != refresh_cookie

    # Subsequent simulator polling and trip start succeed
    buses_res = client.get("/api/v1/admin/simulator/buses")
    assert buses_res.status_code == 200
    sched_id = buses_res.json()[0]["schedules"][0]["id"]

    start_res = client.post(
        "/api/v1/admin/simulator/trips/start",
        headers={"X-CSRF-Token": new_csrf},
        json={"schedule_id": sched_id},
    )
    assert start_res.status_code == 201

    # Cleanup
    db_session.query(GpsRecord).delete()
    db_session.query(Trip).delete()
    db_session.commit()


def test_refresh_rotation_rejects_old_token_and_csrf_mismatch(
    client: TestClient,
) -> None:
    login_res = _login(client, "admin@ps10-demo.example", settings.SEED_ADMIN_PASSWORD)
    csrf1 = login_res.json()["csrf_token"]
    refresh1 = login_res.cookies.get("ps10_refresh_token")

    # Wrong CSRF header -> 403
    bad_csrf = client.post("/api/v1/auth/refresh", headers={"X-CSRF-Token": "wrong-csrf"})
    assert bad_csrf.status_code == 403

    # Valid refresh rotates token
    r1 = client.post("/api/v1/auth/refresh", headers={"X-CSRF-Token": csrf1})
    assert r1.status_code == 200
    csrf2 = r1.json()["csrf_token"]

    # Replaying old refresh token fails with 401 (simulates concurrent uncoordinated refresh)
    client.cookies.set("ps10_refresh_token", refresh1)
    replay = client.post("/api/v1/auth/refresh", headers={"X-CSRF-Token": csrf2})
    assert replay.status_code == 401


def test_expired_and_revoked_refresh_session_rejected(
    client: TestClient, db_session: Session
) -> None:
    login_res = _login(client, "admin@ps10-demo.example", settings.SEED_ADMIN_PASSWORD)
    user_id = uuid.UUID(login_res.json()["user"]["id"])
    csrf = login_res.json()["csrf_token"]

    session = db_session.scalar(
        select(UserSession)
        .where(UserSession.user_id == user_id, UserSession.revoked_at.is_(None))
        .order_by(UserSession.created_at.desc())
        .limit(1)
    )
    assert session is not None

    # Expire refresh session in DB
    session.expires_at = datetime.now(timezone.utc) - timedelta(minutes=1)
    db_session.commit()

    assert (
        client.post("/api/v1/auth/refresh", headers={"X-CSRF-Token": csrf}).status_code
        == 401
    )

    # New login -> revoke session -> both simulator polling and refresh are rejected
    login2 = _login(client, "admin@ps10-demo.example", settings.SEED_ADMIN_PASSWORD)
    csrf2 = login2.json()["csrf_token"]
    client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": csrf2})
    assert client.get("/api/v1/admin/simulator/buses").status_code == 401
    assert (
        client.post("/api/v1/auth/refresh", headers={"X-CSRF-Token": csrf2}).status_code
        in (401, 403)
    )


def test_parent_admin_session_isolation_and_sse_recovery_after_refresh(
    client: TestClient, db_session: Session
) -> None:
    db_session.query(GpsRecord).delete()
    db_session.query(Trip).delete()
    db_session.commit()

    sched = db_session.scalar(select(Schedule).where(Schedule.schedule_code == "SCH-AM-01"))
    assert sched is not None
    trip = create_trip_from_schedule(
        db_session,
        school_id=sched.school_id,
        schedule_id=sched.id,
        service_date=date.today(),
        actor_user_id=None,
        request_id="test-sse-refresh",
        auto_start=True,
    )

    try:
        # Parent logs in, refreshes, and remains isolated from admin endpoints
        p_login = _login(client, "parent1@ps10-demo.example", settings.SEED_PARENT_PASSWORD)
        p_user = p_login.json()["user"]
        p_csrf = p_login.json()["csrf_token"]

        # Expire parent access token -> SSE endpoint returns 401
        expired_parent_jwt = create_access_token(
            user_id=p_user["id"],
            role="PARENT",
            school_id=p_user["school_id"],
            session_id=str(uuid.uuid4()),
            expires_delta=timedelta(minutes=-1),
        )
        client.cookies.delete("ps10_access_token")
        client.cookies.set("ps10_access_token", expired_parent_jwt)
        assert client.get(f"/api/v1/parent/trips/{trip.id}/stream").status_code == 401

        # Refresh restores parent access token
        p_refresh = client.post("/api/v1/auth/refresh", headers={"X-CSRF-Token": p_csrf})
        assert p_refresh.status_code == 200

        # Parent still cannot access admin simulator after refresh
        assert client.get("/api/v1/admin/simulator/buses").status_code == 403

        # Active session & trip authorisation check succeeds for SSE recovery
        parent_row = db_session.scalar(select(User).where(User.email == "parent1@ps10-demo.example"))
        assert parent_row is not None
        active_session = db_session.scalar(
            select(UserSession)
            .where(UserSession.user_id == parent_row.id, UserSession.revoked_at.is_(None))
            .order_by(UserSession.created_at.desc())
            .limit(1)
        )
        assert active_session is not None
        ok, reason, _ = _check_stream_still_authorised(
            parent_row.id, active_session.id, trip.id, parent_row.school_id
        )
        assert ok is True and reason is None
    finally:
        db_session.query(GpsRecord).delete()
        db_session.query(Trip).delete()
        db_session.commit()
