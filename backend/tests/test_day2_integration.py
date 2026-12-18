from datetime import date, datetime, time, timedelta, timezone
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.rate_limit import clear_login_rate_limit
from app.core.security import create_access_token, hash_token, verify_password
from app.core.seed import seed_database
from app.models import (
    AccessLog,
    Bus,
    Route,
    RouteDirection,
    Schedule,
    School,
    Stop,
    Student,
    StudentAssignment,
    Trip,
    TripStatus,
    User,
    UserRole,
    UserSession,
)


def _login(client: TestClient, email: str, password: str):
    return client.post("/api/v1/auth/login", json={"email": email, "password": password})


def test_seed_is_idempotent(db_session: Session) -> None:
    before_students = db_session.scalar(select(func.count(Student.id)))
    before_routes = db_session.scalar(select(func.count(Route.id)))
    seed_database(db_session)
    after_students = db_session.scalar(select(func.count(Student.id)))
    after_routes = db_session.scalar(select(func.count(Route.id)))
    assert before_students == after_students == 4
    assert before_routes == after_routes == 5


def test_cross_school_assignment_rejected_by_db(db_session: Session) -> None:
    other_school = School(
        code=f"OTHER-{uuid.uuid4().hex[:6]}",
        name="Other Synthetic School",
        latitude=11.0,
        longitude=76.9,
    )
    db_session.add(other_school)
    db_session.flush()

    other_student = Student(
        school_id=other_school.id,
        student_code="OTH-001",
        display_name="Other Student",
        grade_label="Grade 3",
    )
    db_session.add(other_student)
    db_session.flush()

    main_schedule = db_session.scalar(select(Schedule).limit(1))
    main_stop = db_session.scalar(select(Stop).limit(1))
    assert main_schedule is not None and main_stop is not None

    bad_assignment = StudentAssignment(
        school_id=main_schedule.school_id,
        student_id=other_student.id,
        schedule_id=main_schedule.id,
        stop_id=main_stop.id,
    )
    db_session.add(bad_assignment)
    with pytest.raises(IntegrityError):
        db_session.flush()
    db_session.rollback()


def test_only_one_active_trip_per_bus(db_session: Session) -> None:
    sched = db_session.scalar(select(Schedule).limit(1))
    assert sched is not None

    t1 = Trip(
        school_id=sched.school_id,
        bus_id=sched.bus_id,
        schedule_id=sched.id,
        service_date=date.today(),
        status=TripStatus.ACTIVE,
    )
    db_session.add(t1)
    db_session.flush()

    t2 = Trip(
        school_id=sched.school_id,
        bus_id=sched.bus_id,
        schedule_id=sched.id,
        service_date=date.today(),
        status=TripStatus.ACTIVE,
    )
    db_session.add(t2)
    with pytest.raises(IntegrityError):
        db_session.flush()
    db_session.rollback()


def test_auth_login_argon2id_me_and_no_secrets_leaked(
    client: TestClient, db_session: Session
) -> None:
    admin = db_session.scalar(select(User).where(User.email == "admin@ps10-demo.example"))
    assert admin is not None
    assert admin.password_hash.startswith("$argon2id$")
    assert verify_password(settings.SEED_ADMIN_PASSWORD, admin.password_hash)

    res = _login(client, "admin@ps10-demo.example", settings.SEED_ADMIN_PASSWORD)
    assert res.status_code == 200
    body = res.json()
    assert body["user"]["role"] == "ADMIN"
    assert "password_hash" not in body["user"]
    assert "ps10_access_token" in res.cookies
    assert "ps10_refresh_token" in res.cookies
    assert "ps10_csrf_token" in res.cookies

    me_res = client.get("/api/v1/auth/me")
    assert me_res.status_code == 200
    assert me_res.json()["email"] == "admin@ps10-demo.example"
    assert "password_hash" not in me_res.json()


def test_invalid_login_and_rate_limiting(client: TestClient) -> None:
    email = "ratelimit-test@ps10-demo.example"
    clear_login_rate_limit(email)
    for _ in range(settings.LOGIN_RATE_LIMIT_MAX_ATTEMPTS):
        res = _login(client, email, "WrongPass123!")
        assert res.status_code == 401
        assert res.json()["error"]["message"] == "Invalid email or password"

    blocked = _login(client, email, "WrongPass123!")
    assert blocked.status_code == 429
    clear_login_rate_limit(email)


def test_expired_token_and_revoked_session_rejected(
    client: TestClient, db_session: Session
) -> None:
    res = _login(client, "parent1@ps10-demo.example", settings.SEED_PARENT_PASSWORD)
    assert res.status_code == 200
    user_id = res.json()["user"]["id"]
    csrf = res.json()["csrf_token"]

    # Expired JWT rejected
    expired_jwt = create_access_token(
        user_id=user_id,
        role="PARENT",
        school_id=res.json()["user"]["school_id"],
        session_id=str(uuid.uuid4()),
        expires_delta=timedelta(minutes=-5),
    )
    client.cookies.clear()
    client.cookies.set("ps10_access_token", expired_jwt)
    assert client.get("/api/v1/auth/me").status_code == 401

    # Re-login and logout -> revoked session rejected
    res2 = _login(client, "parent1@ps10-demo.example", settings.SEED_PARENT_PASSWORD)
    assert res2.status_code == 200
    csrf2 = res2.json()["csrf_token"]
    logout_res = client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": csrf2})
    assert logout_res.status_code == 200
    assert client.get("/api/v1/auth/me").status_code == 401


def test_refresh_rotation_and_csrf_protection(client: TestClient) -> None:
    res = _login(client, "parent1@ps10-demo.example", settings.SEED_PARENT_PASSWORD)
    assert res.status_code == 200
    old_refresh = res.cookies.get("ps10_refresh_token")
    csrf = res.json()["csrf_token"]

    # Missing CSRF -> 403
    no_csrf = client.post("/api/v1/auth/refresh")
    assert no_csrf.status_code == 403

    # Valid CSRF -> rotates refresh token
    rotated = client.post("/api/v1/auth/refresh", headers={"X-CSRF-Token": csrf})
    assert rotated.status_code == 200
    new_refresh = rotated.cookies.get("ps10_refresh_token")
    new_csrf = rotated.json()["csrf_token"]
    assert new_refresh and new_refresh != old_refresh

    # Reusing old refresh token -> 401
    client.cookies.set("ps10_refresh_token", old_refresh)
    reused = client.post("/api/v1/auth/refresh", headers={"X-CSRF-Token": new_csrf})
    assert reused.status_code == 401


def test_authorisation_rbac_and_parent_isolation(
    client: TestClient, db_session: Session
) -> None:
    # Unauthenticated rejected
    assert client.get("/api/v1/admin/summary").status_code == 401
    assert client.get("/api/v1/parent/children").status_code == 401

    # Login as parent1 (2 children)
    res = _login(client, "parent1@ps10-demo.example", settings.SEED_PARENT_PASSWORD)
    assert res.status_code == 200

    # Parent cannot access admin endpoints
    assert client.get("/api/v1/admin/summary").status_code == 403

    # Parent1 sees both authorised children
    children_res = client.get("/api/v1/parent/children")
    assert children_res.status_code == 200
    children = children_res.json()
    assert len(children) == 2

    # Parent1 can access own child detail
    own_detail = client.get(f"/api/v1/parent/children/{children[0]['id']}")
    assert own_detail.status_code == 200

    # Parent1 cannot access parent2's child
    other_student = db_session.scalar(select(Student).where(Student.student_code == "STU-003"))
    assert other_student is not None
    forbidden = client.get(f"/api/v1/parent/children/{other_student.id}")
    assert forbidden.status_code == 403

    # Verify DENIED access log was recorded
    denied_log = db_session.scalar(
        select(AccessLog)
        .where(AccessLog.action == "READ_STUDENT", AccessLog.outcome == "DENIED")
        .order_by(AccessLog.created_at.desc())
    )
    assert denied_log is not None


def test_parent_cannot_access_unauthorised_trip(
    client: TestClient, db_session: Session
) -> None:
    # Create an active trip on parent2's student's schedule (SCH-AM-03)
    sch3 = db_session.scalar(select(Schedule).where(Schedule.schedule_code == "SCH-AM-03"))
    assert sch3 is not None
    trip = Trip(
        school_id=sch3.school_id,
        bus_id=sch3.bus_id,
        schedule_id=sch3.id,
        service_date=date.today(),
        status=TripStatus.ACTIVE,
        started_at=datetime.now(timezone.utc),
    )
    db_session.add(trip)
    db_session.commit()

    try:
        _login(client, "parent1@ps10-demo.example", settings.SEED_PARENT_PASSWORD)
        assert client.get(f"/api/v1/parent/trips/{trip.id}").status_code == 403
        assert client.get("/api/v1/parent/trips/active").json() == []
    finally:
        db_session.delete(trip)
        db_session.commit()


def test_rls_enforced_for_runtime_role(db_session: Session) -> None:
    parent1 = db_session.scalar(select(User).where(User.email == "parent1@ps10-demo.example"))
    assert parent1 is not None

    db_session.execute(text("SET LOCAL ROLE ps10_app_runtime"))
    db_session.execute(
        text("SELECT set_config('app.current_school_id', :sid, true)"),
        {"sid": str(parent1.school_id)},
    )
    db_session.execute(
        text("SELECT set_config('app.current_user_id', :uid, true)"),
        {"uid": str(parent1.id)},
    )
    db_session.execute(text("SELECT set_config('app.current_role', 'PARENT', true)"))

    visible_students = db_session.scalars(select(Student)).all()
    assert len(visible_students) == 2
    assert {s.student_code for s in visible_students} == {"STU-001", "STU-002"}


def test_csv_import_valid_invalid_duplicate_and_schedule_edit(
    client: TestClient, db_session: Session
) -> None:
    login_res = _login(client, "admin@ps10-demo.example", settings.SEED_ADMIN_PASSWORD)
    csrf = login_res.json()["csrf_token"]

    valid_csv = (
        "route_code,route_name,direction,stop_code,stop_name,stop_sequence,latitude,longitude,distance_from_start_km\n"
        "RT-TEST-01,Test Route,MORNING_PICKUP,STP-T-1,Test Stop 1,1,11.01,76.95,0.0\n"
        "RT-TEST-01,Test Route,MORNING_PICKUP,STP-T-2,Test Stop 2,2,11.02,76.96,2.0\n"
    )
    invalid_csv = (
        "route_code,route_name,direction,stop_code,stop_name,stop_sequence,latitude,longitude,distance_from_start_km\n"
        "RT-BAD-99,Bad Route,MORNING_PICKUP,STP-B-1,Bad Stop 1,1,11.01,76.95,0.0\n"
        "RT-BAD-99,Bad Route,MORNING_PICKUP,STP-B-2,Bad Stop 2,3,99.50,76.96,2.0\n"
    )

    bad_res = client.post(
        "/api/v1/admin/routes/import-csv",
        headers={"X-CSRF-Token": csrf},
        files={"file": ("invalid.csv", invalid_csv.encode("utf-8"), "text/csv")},
    )
    assert bad_res.status_code == 400
    assert db_session.scalar(select(Route).where(Route.route_code == "RT-BAD-99")) is None

    ok_res = client.post(
        "/api/v1/admin/routes/import-csv",
        headers={"X-CSRF-Token": csrf},
        files={"file": ("valid.csv", valid_csv.encode("utf-8"), "text/csv")},
    )
    assert ok_res.status_code == 201
    assert ok_res.json()["routes_created"] == 1

    dup_res = client.post(
        "/api/v1/admin/routes/import-csv",
        headers={"X-CSRF-Token": csrf},
        files={"file": ("valid.csv", valid_csv.encode("utf-8"), "text/csv")},
    )
    assert dup_res.status_code == 409

    # Cleanup imported test route/stops
    imported_route = db_session.scalar(select(Route).where(Route.route_code == "RT-TEST-01"))
    if imported_route:
        db_session.delete(imported_route)
        db_session.commit()
    for code in ("STP-T-1", "STP-T-2"):
        stp = db_session.scalar(select(Stop).where(Stop.stop_code == code))
        if stp:
            db_session.delete(stp)
    db_session.commit()

    # Schedule stop edit validation
    scheds = client.get("/api/v1/admin/schedules").json()
    first_sched = scheds[0]
    first_stop = first_sched["schedule_stops"][0]
    patch_res = client.patch(
        f"/api/v1/admin/schedules/{first_sched['id']}/stops/{first_stop['stop_id']}",
        headers={"X-CSRF-Token": csrf},
        json={"planned_arrival_time": "07:20:00"},
    )
    assert patch_res.status_code == 200
    assert patch_res.json()["planned_arrival_time"] == "07:20:00"


def test_parent_deletion_request_and_admin_review(client: TestClient) -> None:
    p_login = _login(client, "parent3@ps10-demo.example", settings.SEED_PARENT_PASSWORD)
    p_csrf = p_login.json()["csrf_token"]

    create_res = client.post(
        "/api/v1/parent/deletion-requests",
        headers={"X-CSRF-Token": p_csrf},
        json={"reason": "Synthetic test deletion request for Day 2 privacy check."},
    )
    assert create_res.status_code == 201
    req_id = create_res.json()["id"]
    assert create_res.json()["status"] == "PENDING"

    a_login = _login(client, "admin@ps10-demo.example", settings.SEED_ADMIN_PASSWORD)
    a_csrf = a_login.json()["csrf_token"]
    review_res = client.patch(
        f"/api/v1/admin/deletion-requests/{req_id}",
        headers={"X-CSRF-Token": a_csrf},
        json={"status": "APPROVED", "review_notes": "Approved in Day 2 test"},
    )
    assert review_res.status_code == 200
    assert review_res.json()["status"] == "APPROVED"
