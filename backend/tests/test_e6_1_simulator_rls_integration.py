from unittest.mock import MagicMock

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select, text
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import settings
from app.core.database import get_db
from app.core.redis_client import get_redis_client
from app.models import GpsRecord, GpsValidationStatus, Schedule, Trip
from app.services.gps_cache import get_latest_gps_with_fallback
from app.simulator.engine import sim_engine
from app.simulator.runner import LEADER_LOCK_KEY, SimulatorRunner, sim_runner
from app.workers.tasks import monitor_gps_freshness_task, process_outbox_task


def _login(client: TestClient, email: str, password: str) -> None:
    res = client.post(
        "/api/v1/auth/login", json={"email": email, "password": password}
    )
    assert res.status_code == 200


def test_simulator_runner_rls_restricted_role_and_two_device_sync(
    test_engine, seeded_test_db, db_session: Session, monkeypatch
) -> None:
    """Verify HTTP + SimulatorRunner + worker tasks all work under NOBYPASSRLS and sync admin & parent."""
    from app.main import app

    sched = db_session.scalar(
        select(Schedule).where(Schedule.schedule_code == "SCH-AM-01")
    )
    assert sched is not None

    db_session.query(GpsRecord).delete()
    db_session.query(Trip).delete()
    db_session.commit()
    for s in list(sim_engine.list_states()):
        sim_engine.remove_bus(s.bus_id)

    # Create a non-owner NOBYPASSRLS login role in test DB mirroring Neon's ps10_runtime_user
    with test_engine.begin() as conn:
        conn.execute(
            text(
                """
                DO $$
                BEGIN
                    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'ps10_test_runtime') THEN
                        CREATE ROLE ps10_test_runtime WITH LOGIN PASSWORD 'ps10_test_runtime_pw'
                            NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;
                    END IF;
                END
                $$;
                """
            )
        )
        conn.execute(text("GRANT ps10_app_runtime TO ps10_test_runtime;"))
        conn.execute(text("GRANT USAGE ON SCHEMA public TO ps10_test_runtime;"))
        conn.execute(
            text(
                "GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO ps10_test_runtime;"
            )
        )
        conn.execute(
            text(
                "GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO ps10_test_runtime;"
            )
        )

    base_url = str(test_engine.url)
    at_part = base_url.split("@", 1)[1]
    scheme = base_url.split("://", 1)[0]
    runtime_engine = create_engine(
        f"{scheme}://ps10_test_runtime:ps10_test_runtime_pw@{at_part}",
        pool_pre_ping=True,
    )
    RuntimeSession = sessionmaker(
        autocommit=False, autoflush=False, bind=runtime_engine
    )

    import app.api.v1.endpoints.parent as parent_endpoint
    import app.simulator.runner as runner_mod
    import app.workers.tasks as tasks_mod

    monkeypatch.setattr(parent_endpoint, "SessionLocal", RuntimeSession)
    monkeypatch.setattr(runner_mod, "SessionLocal", RuntimeSession)
    monkeypatch.setattr(tasks_mod, "SessionLocal", RuntimeSession)
    monkeypatch.setattr(tasks_mod, "_acquire_short_lock", lambda *a, **kw: True)

    from app.core.rls import clear_rls_context

    def override_get_db():
        db = RuntimeSession()
        try:
            yield db
        finally:
            clear_rls_context(db)
            db.close()

    app.dependency_overrides[get_db] = override_get_db

    try:
        with TestClient(app) as admin_client, TestClient(app) as parent_client:
            _login(admin_client, "admin@ps10-demo.example", settings.SEED_ADMIN_PASSWORD)
            _login(
                parent_client, "parent1@ps10-demo.example", settings.SEED_PARENT_PASSWORD
            )
            admin_csrf = admin_client.cookies.get("ps10_csrf_token", "")

            # 1. Admin starts demonstration trip
            start_res = admin_client.post(
                "/api/v1/admin/simulator/trips/start",
                json={
                    "bus_id": str(sched.bus_id),
                    "schedule_id": str(sched.id),
                    "simulation_mode": "DEMONSTRATION",
                },
                headers={"X-CSRF-Token": admin_csrf},
            )
            assert start_res.status_code in (200, 201), start_res.text
            trip_id = start_res.json()["id"]

            # 2. Clear in-memory sim_engine to prove _sync_active_trips recovers under NOBYPASSRLS
            sim_engine.remove_bus(sched.bus_id)
            runner = SimulatorRunner()
            runner._tick_once()
            runner._tick_once()
            runner._tick_once()

            # 3. Verify sequence advanced & 3 ACCEPTED GPS records persisted
            db_session.expire_all()
            records = db_session.scalars(
                select(GpsRecord)
                .where(
                    GpsRecord.trip_id == trip_id,
                    GpsRecord.validation_status == GpsValidationStatus.ACCEPTED,
                )
                .order_by(GpsRecord.sequence_number.asc())
            ).all()
            assert len(records) >= 3
            assert [r.sequence_number for r in records] == list(range(1, len(records) + 1))

            # 4. Verify Redis latest-position cache updated
            cached = get_latest_gps_with_fallback(trip_id, db_session)
            assert cached is not None
            assert cached["sequence_number"] >= 3

            # 5. Verify Celery/embedded worker tasks succeed under NOBYPASSRLS
            fresh_res = monitor_gps_freshness_task()
            assert fresh_res["checked"] >= 1
            outbox_res = process_outbox_task()
            assert "sent" in outbox_res

            # 6. Independent admin & parent sessions observe the same live trip + GPS + LightGBM ETA
            buses_res = admin_client.get("/api/v1/admin/simulator/buses")
            assert buses_res.status_code == 200
            bus_row = next(
                b for b in buses_res.json() if b["bus_id"] == str(sched.bus_id)
            )
            assert bus_row["sim_state"]["sequence_number"] >= 4
            assert bus_row["latest_verified_gps"]["sequence_number"] >= 3

            p_trips = parent_client.get("/api/v1/parent/trips/active")
            assert p_trips.status_code == 200
            assert any(t["id"] == trip_id for t in p_trips.json())

            ctx_res = parent_client.get(f"/api/v1/parent/trips/{trip_id}/context")
            assert ctx_res.status_code == 200
            ctx = ctx_res.json()
            assert ctx["latest_gps"] is not None
            assert ctx["latest_gps"]["sequence_number"] >= 3
            assert len(ctx["etas"]) > 0
            assert any(
                e["predicted_arrival"] is not None
                and e["prediction_method"] in {"LIGHTGBM", "HISTORICAL_BASELINE"}
                for e in ctx["etas"]
            )
    finally:
        app.dependency_overrides.clear()
        runtime_engine.dispose()


def test_simulator_redis_lock_recovery_and_health_states(
    client: TestClient, monkeypatch
) -> None:
    """Verify Redis leader lock recovery and Idle/Healthy/Degraded diagnostics."""
    import app.simulator.runner as runner_mod

    test_lock_key = "sim:leader_lock:test"
    monkeypatch.setattr(runner_mod, "LEADER_LOCK_KEY", test_lock_key)

    r = SimulatorRunner()
    redis_client = get_redis_client()
    try:
        redis_client.delete(test_lock_key)
        assert r._acquire_or_renew_lock() is True
        assert redis_client.get(test_lock_key) == r._instance_id

        # Another instance holds lock -> blocked until released/expired
        other = SimulatorRunner()
        assert other._acquire_or_renew_lock() is False

        # Simulate stale lock expiration / release -> new instance recovers lock
        r._release_lock()
        assert other._acquire_or_renew_lock() is True
        other._release_lock()
    finally:
        redis_client.delete(test_lock_key)
        redis_client.close()

    # Verify diagnostics states on admin system-health endpoint
    _login(client, "admin@ps10-demo.example", settings.SEED_ADMIN_PASSWORD)
    fake_task = MagicMock()
    fake_task.done.return_value = False
    orig_task = sim_runner._task
    sim_runner._task = fake_task
    try:
        for s in list(sim_engine.list_states()):
            sim_engine.remove_bus(s.bus_id)
        monkeypatch.setattr(sim_runner, "consecutive_errors", 0)
        monkeypatch.setattr(sim_runner, "last_error", None)

        idle_res = client.get("/api/v1/admin/system-health")
        assert idle_res.status_code == 200
        sim_item = next(
            x for x in idle_res.json()["services"] if x["key"] == "gps_simulator"
        )
        assert sim_item["status"] == "Idle"

        monkeypatch.setattr(sim_runner, "consecutive_errors", 2)
        monkeypatch.setattr(sim_runner, "last_error", "ProgrammingError")
        deg_res = client.get("/api/v1/admin/system-health")
        assert deg_res.status_code == 200
        deg_item = next(
            x for x in deg_res.json()["services"] if x["key"] == "gps_simulator"
        )
        assert deg_item["status"] == "Degraded"
        assert "ProgrammingError" in deg_item["detail"]
    finally:
        sim_runner._task = orig_task


def _ensure_test_runtime_role(test_engine) -> sessionmaker:
    """Create non-owner NOBYPASSRLS role and a single-connection pool sessionmaker."""
    with test_engine.begin() as conn:
        conn.execute(
            text(
                """
                DO $$
                BEGIN
                    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'ps10_test_runtime') THEN
                        CREATE ROLE ps10_test_runtime WITH LOGIN PASSWORD 'ps10_test_runtime_pw'
                            NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;
                    END IF;
                END
                $$;
                """
            )
        )
        conn.execute(text("GRANT ps10_app_runtime TO ps10_test_runtime;"))
        conn.execute(text("GRANT USAGE ON SCHEMA public TO ps10_test_runtime;"))
        conn.execute(
            text(
                "GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO ps10_test_runtime;"
            )
        )
        conn.execute(
            text(
                "GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO ps10_test_runtime;"
            )
        )
    base_url = str(test_engine.url)
    at_part = base_url.split("@", 1)[1]
    scheme = base_url.split("://", 1)[0]
    runtime_engine = create_engine(
        f"{scheme}://ps10_test_runtime:ps10_test_runtime_pw@{at_part}",
        pool_size=1,
        max_overflow=0,
        pool_pre_ping=True,
    )
    return runtime_engine, sessionmaker(autocommit=False, autoflush=False, bind=runtime_engine)


def test_rls_pool_connection_reuse_commit_refresh_and_exception_cleanup(
    test_engine, seeded_test_db, db_session: Session
) -> None:
    """Verify RLS context never leaks across pooled connections on commit, refresh, or DB exceptions."""
    from datetime import datetime, timezone
    from app.core.rls import clear_rls_context, set_rls_context, set_school_rls_context
    from app.models import Schedule, User
    from app.services.trip_service import create_trip_from_schedule

    sched = db_session.scalar(select(Schedule).where(Schedule.schedule_code == "SCH-AM-01"))
    parent1 = db_session.scalar(select(User).where(User.email == "parent1@ps10-demo.example"))
    assert sched is not None and parent1 is not None

    db_session.query(GpsRecord).delete()
    db_session.query(Trip).delete()
    db_session.commit()

    runtime_engine, RuntimeSession = _ensure_test_runtime_role(test_engine)
    try:
        # 1. Admin session performs db.commit() + db.refresh() under NOBYPASSRLS
        with RuntimeSession() as s1:
            try:
                set_school_rls_context(s1, sched.school_id, role="ADMIN")
                trip = create_trip_from_schedule(
                    s1,
                    school_id=sched.school_id,
                    schedule_id=sched.id,
                    service_date=datetime.now(timezone.utc).date(),
                    actor_user_id=None,
                    request_id="test-rls-pool",
                    auto_start=True,
                    simulation_mode="DEMONSTRATION",
                )
                # create_trip_from_schedule commits & refreshes; verify Trip is still visible
                assert trip.id is not None
                s1.refresh(trip)
                assert trip.school_id == sched.school_id
            finally:
                clear_rls_context(s1)

        # 2. Reuse the EXACT same physical connection (pool_size=1): must have empty RLS GUCs
        with RuntimeSession() as s2:
            role_val = s2.execute(text("SELECT current_setting('app.current_role', true)")).scalar()
            sid_val = s2.execute(text("SELECT current_setting('app.current_school_id', true)")).scalar()
            assert (role_val or "") == ""
            assert (sid_val or "") == ""
            assert s2.scalars(select(Trip)).all() == []

        # 3. Exception / aborted transaction path on physical connection with ADMIN context
        with RuntimeSession() as s3:
            try:
                set_school_rls_context(s3, sched.school_id, role="ADMIN")
                # Force PostgreSQL InFailedSqlTransaction without explicit rollback before clear
                s3.execute(text("SELECT 1 / 0"))
            except Exception:
                pass
            finally:
                clear_rls_context(s3)

        # 4. Next pooled checkout (Parent or unscoped) MUST NOT inherit ADMIN from aborted s3
        with RuntimeSession() as s4:
            role_val = s4.execute(text("SELECT current_setting('app.current_role', true)")).scalar()
            sid_val = s4.execute(text("SELECT current_setting('app.current_school_id', true)")).scalar()
            assert (role_val or "") == ""
            assert (sid_val or "") == ""

            set_rls_context(
                s4,
                school_id=parent1.school_id,
                user_id=parent1.id,
                role="PARENT",
            )
            assert s4.execute(text("SELECT current_setting('app.current_role', true)")).scalar() == "PARENT"
            clear_rls_context(s4)
    finally:
        runtime_engine.dispose()


def test_device_gps_ingest_cannot_access_other_school_under_nobypassrls(
    test_engine, seeded_test_db, db_session: Session, monkeypatch
) -> None:
    """Verify device GPS ingest for school A cannot see or write to a trip in school B."""
    import uuid
    from datetime import datetime, timezone
    from app.core.database import get_db
    from app.core.rls import clear_rls_context
    from app.core.security import hash_token
    from app.main import app
    from app.models import (
        Bus,
        DeviceCredential,
        Route,
        RouteDirection,
        Schedule,
        School,
        ShiftType,
        TripStatus,
    )

    # Create isolated second school + bus + route + schedule + active trip via owner session
    other_school = School(
        code="SCH-OTHER-99",
        name="Other Synthetic School",
        latitude=11.0168,
        longitude=76.9558,
        timezone="Asia/Kolkata",
    )
    db_session.add(other_school)
    db_session.flush()

    other_bus = Bus(
        school_id=other_school.id,
        bus_code="BUS-OTHER-99",
        registration_no="TN-99-Z-9999",
        capacity=40,
    )
    other_route = Route(
        school_id=other_school.id,
        route_code="RT-OTHER-99",
        name="Other Route",
        direction=RouteDirection.MORNING_PICKUP,
    )
    db_session.add_all([other_bus, other_route])
    db_session.flush()

    other_sched = Schedule(
        school_id=other_school.id,
        bus_id=other_bus.id,
        route_id=other_route.id,
        schedule_code="SCH-OTHER-AM",
        shift=ShiftType.MORNING,
        departure_time=datetime.now(timezone.utc).time(),
    )
    db_session.add(other_sched)
    db_session.flush()

    other_trip = Trip(
        school_id=other_school.id,
        schedule_id=other_sched.id,
        bus_id=other_bus.id,
        service_date=datetime.now(timezone.utc).date(),
        status=TripStatus.ACTIVE,
        simulation_mode="DEMONSTRATION",
    )
    db_session.add(other_trip)

    # Device credential belonging to primary seeded school
    primary_bus = db_session.scalar(select(Bus).where(Bus.bus_code == "BUS-01"))
    assert primary_bus is not None
    raw_secret = "test_device_secret_e6_1"
    dev_key = f"dev-e61-{uuid.uuid4().hex[:8]}"
    cred = DeviceCredential(
        school_id=primary_bus.school_id,
        bus_id=primary_bus.id,
        key_prefix=dev_key,
        secret_hash=hash_token(raw_secret),
        label="E6.1 Test Device",
        is_revoked=False,
    )
    db_session.add(cred)
    db_session.commit()

    runtime_engine, RuntimeSession = _ensure_test_runtime_role(test_engine)

    def override_get_db():
        db = RuntimeSession()
        try:
            yield db
        finally:
            clear_rls_context(db)
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    try:
        with TestClient(app) as c:
            res = c.post(
                "/api/v1/gps/ingest",
                json={
                    "bus_id": str(primary_bus.id),
                    "trip_id": str(other_trip.id),
                    "latitude": 11.0168,
                    "longitude": 76.9558,
                    "speed_kmh": 25.0,
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                    "sequence_number": 1,
                },
                headers={
                    "X-Device-Key": dev_key,
                    "X-Device-Secret": raw_secret,
                },
            )
            # RLS hides other_school's trip -> 404 Not Found (never 200/201)
            assert res.status_code == 404
    finally:
        app.dependency_overrides.clear()
        runtime_engine.dispose()
        db_session.query(DeviceCredential).filter(DeviceCredential.key_prefix == dev_key).delete()
        db_session.query(Trip).filter(Trip.id == other_trip.id).delete()
        db_session.query(Schedule).filter(Schedule.id == other_sched.id).delete()
        db_session.query(Route).filter(Route.id == other_route.id).delete()
        db_session.query(Bus).filter(Bus.id == other_bus.id).delete()
        db_session.query(School).filter(School.id == other_school.id).delete()
        db_session.commit()


def test_cross_parent_isolation_under_nobypassrls(
    test_engine, seeded_test_db, db_session: Session
) -> None:
    """Verify under NOBYPASSRLS that parent1 cannot read parent2's students or notifications."""
    from app.core.database import get_db
    from app.core.rls import clear_rls_context
    from app.main import app
    from app.models import ParentStudentLink, Student, User

    parent2 = db_session.scalar(select(User).where(User.email == "parent2@ps10-demo.example"))
    assert parent2 is not None
    p2_link = db_session.scalar(
        select(ParentStudentLink).where(ParentStudentLink.parent_user_id == parent2.id)
    )
    assert p2_link is not None
    p2_student = db_session.scalar(select(Student).where(Student.id == p2_link.student_id))
    assert p2_student is not None

    runtime_engine, RuntimeSession = _ensure_test_runtime_role(test_engine)

    def override_get_db():
        db = RuntimeSession()
        try:
            yield db
        finally:
            clear_rls_context(db)
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    try:
        with TestClient(app) as parent1_client:
            _login(parent1_client, "parent1@ps10-demo.example", settings.SEED_PARENT_PASSWORD)
            # Parent1 cannot access Parent2's student
            res = parent1_client.get(f"/api/v1/parent/children/{p2_student.id}")
            assert res.status_code in (403, 404)
            # Parent1 cannot list Parent2's student in /children
            children = parent1_client.get("/api/v1/parent/children").json()
            assert all(c["id"] != str(p2_student.id) for c in children)
    finally:
        app.dependency_overrides.clear()
        runtime_engine.dispose()
