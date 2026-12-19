from datetime import date, datetime, timedelta, timezone
import time as pytime
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import generate_opaque_token, hash_token
from app.models import (
    Bus,
    DeviceCredential,
    GpsRecord,
    GpsValidationStatus,
    Schedule,
    School,
    ShiftType,
    Trip,
    TripStatus,
)
from app.services.geo import GpsFreshness, compute_freshness, haversine_km
from app.services.gps_cache import (
    get_latest_gps_from_cache,
    get_latest_gps_with_fallback,
    invalidate_trip_gps_cache,
)
from app.services.trip_service import create_trip_from_schedule, transition_trip_status
from app.simulator.engine import GpsSimulationEngine, TrafficCondition


def _login(client: TestClient, email: str, password: str):
    return client.post("/api/v1/auth/login", json={"email": email, "password": password})


def _cleanup_active_trips(db: Session) -> None:
    db.query(GpsRecord).delete()
    db.query(Trip).delete()
    db.commit()


def test_gps_unique_trip_sequence_and_cross_school_fk(db_session: Session) -> None:
    _cleanup_active_trips(db_session)
    sched = db_session.scalar(select(Schedule).where(Schedule.schedule_code == "SCH-AM-01"))
    assert sched is not None

    trip = create_trip_from_schedule(
        db_session,
        school_id=sched.school_id,
        schedule_id=sched.id,
        service_date=date.today(),
        actor_user_id=None,
        request_id="test-gps-fk",
        auto_start=True,
    )

    now = datetime.now(timezone.utc)
    r1 = GpsRecord(
        school_id=trip.school_id,
        bus_id=trip.bus_id,
        trip_id=trip.id,
        sequence_number=1,
        latitude=11.05,
        longitude=76.95,
        speed_kmh=30.0,
        recorded_at=now,
        validation_status=GpsValidationStatus.ACCEPTED,
    )
    db_session.add(r1)
    db_session.commit()

    # Duplicate (trip_id, sequence_number) rejected
    r_dup = GpsRecord(
        school_id=trip.school_id,
        bus_id=trip.bus_id,
        trip_id=trip.id,
        sequence_number=1,
        latitude=11.05,
        longitude=76.95,
        speed_kmh=30.0,
        recorded_at=now,
        validation_status=GpsValidationStatus.ACCEPTED,
    )
    db_session.add(r_dup)
    with pytest.raises(IntegrityError):
        db_session.flush()
    db_session.rollback()

    # Cross-bus / cross-school reference rejected by composite FK
    other_bus = db_session.scalar(select(Bus).where(Bus.bus_code == "BUS-02"))
    assert other_bus is not None
    r_cross = GpsRecord(
        school_id=trip.school_id,
        bus_id=other_bus.id,
        trip_id=trip.id,
        sequence_number=2,
        latitude=11.05,
        longitude=76.95,
        speed_kmh=30.0,
        recorded_at=now,
        validation_status=GpsValidationStatus.ACCEPTED,
    )
    db_session.add(r_cross)
    with pytest.raises(IntegrityError):
        db_session.flush()
    db_session.rollback()
    _cleanup_active_trips(db_session)


def test_simulator_movement_pause_dwell_disconnect_reconnect_and_completion(
    db_session: Session,
) -> None:
    _cleanup_active_trips(db_session)
    sched_am = db_session.scalar(select(Schedule).where(Schedule.schedule_code == "SCH-AM-01"))
    sched_pm = db_session.scalar(select(Schedule).where(Schedule.schedule_code == "SCH-PM-02"))
    assert sched_am is not None and sched_pm is not None

    trip_am = create_trip_from_schedule(
        db_session,
        school_id=sched_am.school_id,
        schedule_id=sched_am.id,
        service_date=date.today(),
        actor_user_id=None,
        request_id="test-sim-am",
        auto_start=True,
    )
    trip_pm = create_trip_from_schedule(
        db_session,
        school_id=sched_pm.school_id,
        schedule_id=sched_pm.id,
        service_date=date.today(),
        actor_user_id=None,
        request_id="test-sim-pm",
        auto_start=True,
    )

    engine = GpsSimulationEngine(seed=42)
    state_am = engine.attach_active_trip(db_session, trip_am)
    state_pm = engine.attach_active_trip(db_session, trip_pm)

    # Evening direction reverses waypoints (starts at school stop)
    assert state_pm.shift == ShiftType.EVENING
    assert state_pm.waypoints[0] != state_am.waypoints[0]

    # Traffic speed bounds & movement along geometry (use past base time so future tolerance isn't tripped)
    state_am.traffic = TrafficCondition.HEAVY
    t0 = datetime.now(timezone.utc) - timedelta(minutes=60)
    res0 = engine.step_bus_and_ingest(db_session, trip_am.bus_id, dt_seconds=0.0, now=t0)
    assert res0 is not None and res0.status == "ACCEPTED"

    res1 = engine.step_bus_and_ingest(
        db_session, trip_am.bus_id, dt_seconds=10.0, now=t0 + timedelta(seconds=10)
    )
    assert res1 is not None and res1.status == "ACCEPTED"
    assert state_am.speed_kmh <= 15.0

    # Pause movement -> speed 0, coords unchanged
    lat_before, lon_before = state_am.latitude, state_am.longitude
    state_am.paused = True
    engine.step_bus_and_ingest(
        db_session, trip_am.bus_id, dt_seconds=10.0, now=t0 + timedelta(seconds=20)
    )
    assert state_am.speed_kmh == 0.0
    assert state_am.latitude == lat_before and state_am.longitude == lon_before

    # Resume & disconnect GPS -> bus moves internally, observations buffered, cache unchanged
    state_am.paused = False
    state_am.traffic = TrafficCondition.NORMAL
    state_am.gps_connected = False
    cached_before = get_latest_gps_from_cache(trip_am.id)
    assert cached_before is not None

    engine.step_bus_and_ingest(
        db_session, trip_am.bus_id, dt_seconds=20.0, now=t0 + timedelta(seconds=40)
    )
    engine.step_bus_and_ingest(
        db_session, trip_am.bus_id, dt_seconds=20.0, now=t0 + timedelta(seconds=60)
    )
    assert len(state_am.buffered_observations) == 2
    assert (state_am.latitude, state_am.longitude) != (lat_before, lon_before)
    cached_during = get_latest_gps_from_cache(trip_am.id)
    assert cached_during["sequence_number"] == cached_before["sequence_number"]

    # Reconnect GPS -> flushes buffered observations into history and updates latest cache
    flushed = engine.reconnect_and_flush(db_session, trip_am.bus_id)
    assert len(flushed) == 2
    assert all(r.status == "ACCEPTED" for r in flushed)
    cached_after = get_latest_gps_from_cache(trip_am.id)
    assert cached_after["sequence_number"] > cached_before["sequence_number"]

    # Advance until route completion
    tick = 70
    for _ in range(120):
        if state_am.completed:
            break
        engine.step_bus_and_ingest(
            db_session, trip_am.bus_id, dt_seconds=30.0, now=t0 + timedelta(seconds=tick)
        )
        tick += 30

    assert state_am.completed is True
    db_session.refresh(trip_am)
    assert trip_am.status == TripStatus.COMPLETED
    assert get_latest_gps_from_cache(trip_am.id) is None

    _cleanup_active_trips(db_session)


def test_gps_ingest_auth_validation_late_duplicate_and_redis_fallback(
    client: TestClient, db_session: Session
) -> None:
    _cleanup_active_trips(db_session)
    sched = db_session.scalar(select(Schedule).where(Schedule.schedule_code == "SCH-AM-01"))
    assert sched is not None

    trip = create_trip_from_schedule(
        db_session,
        school_id=sched.school_id,
        schedule_id=sched.id,
        service_date=date.today(),
        actor_user_id=None,
        request_id="test-ingest",
        auto_start=True,
    )

    raw_secret = generate_opaque_token(24)
    cred = db_session.scalar(
        select(DeviceCredential).where(DeviceCredential.bus_id == trip.bus_id)
    )
    assert cred is not None
    cred.secret_hash = hash_token(raw_secret)
    db_session.commit()

    # Invalid device secret -> 401
    bad_auth = client.post(
        "/api/v1/gps/ingest",
        headers={"X-Device-Key": cred.key_prefix, "X-Device-Secret": "wrong-secret"},
        json={
            "bus_id": str(trip.bus_id),
            "trip_id": str(trip.id),
            "latitude": 11.0785,
            "longitude": 76.9412,
            "speed_kmh": 30.0,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "sequence_number": 1,
        },
    )
    assert bad_auth.status_code == 401

    # Wrong bus -> 403
    other_bus = db_session.scalar(select(Bus).where(Bus.bus_code == "BUS-02"))
    assert other_bus is not None
    wrong_bus = client.post(
        "/api/v1/gps/ingest",
        headers={"X-Device-Key": cred.key_prefix, "X-Device-Secret": raw_secret},
        json={
            "bus_id": str(other_bus.id),
            "trip_id": str(trip.id),
            "latitude": 11.0785,
            "longitude": 76.9412,
            "speed_kmh": 30.0,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "sequence_number": 1,
        },
    )
    assert wrong_bus.status_code == 403

    t_base = datetime.now(timezone.utc) - timedelta(seconds=60)
    headers = {"X-Device-Key": cred.key_prefix, "X-Device-Secret": raw_secret}

    # Valid point seq 1 at t_base
    r1 = client.post(
        "/api/v1/gps/ingest",
        headers=headers,
        json={
            "bus_id": str(trip.bus_id),
            "trip_id": str(trip.id),
            "latitude": 11.0785,
            "longitude": 76.9412,
            "speed_kmh": 30.0,
            "timestamp": t_base.isoformat(),
            "sequence_number": 1,
        },
    )
    assert r1.status_code == 200
    assert r1.json()["status"] == "ACCEPTED"
    assert r1.json()["cache_updated"] is True

    # Valid newer point seq 3 at t_base + 30s (within ~250m)
    r3 = client.post(
        "/api/v1/gps/ingest",
        headers=headers,
        json={
            "bus_id": str(trip.bus_id),
            "trip_id": str(trip.id),
            "latitude": 11.0765,
            "longitude": 76.9418,
            "speed_kmh": 32.0,
            "timestamp": (t_base + timedelta(seconds=30)).isoformat(),
            "sequence_number": 3,
        },
    )
    assert r3.status_code == 200
    assert r3.json()["status"] == "ACCEPTED"
    assert r3.json()["cache_updated"] is True

    # Valid late historical point seq 2 at t_base + 15s (accepted into history, does NOT overwrite seq 3 cache!)
    r2_late = client.post(
        "/api/v1/gps/ingest",
        headers=headers,
        json={
            "bus_id": str(trip.bus_id),
            "trip_id": str(trip.id),
            "latitude": 11.0775,
            "longitude": 76.9415,
            "speed_kmh": 31.0,
            "timestamp": (t_base + timedelta(seconds=15)).isoformat(),
            "sequence_number": 2,
        },
    )
    assert r2_late.status_code == 200
    assert r2_late.json()["status"] == "ACCEPTED"
    assert r2_late.json()["cache_updated"] is False
    assert get_latest_gps_from_cache(trip.id)["sequence_number"] == 3

    # Identical duplicate seq 3 -> DUPLICATE_IGNORED
    dup = client.post(
        "/api/v1/gps/ingest",
        headers=headers,
        json={
            "bus_id": str(trip.bus_id),
            "trip_id": str(trip.id),
            "latitude": 11.0765,
            "longitude": 76.9418,
            "speed_kmh": 32.0,
            "timestamp": (t_base + timedelta(seconds=30)).isoformat(),
            "sequence_number": 3,
        },
    )
    assert dup.status_code == 200
    assert dup.json()["status"] == "DUPLICATE_IGNORED"

    # Conflicting duplicate seq 3 -> 409 Conflict
    conflict = client.post(
        "/api/v1/gps/ingest",
        headers=headers,
        json={
            "bus_id": str(trip.bus_id),
            "trip_id": str(trip.id),
            "latitude": 11.0999,
            "longitude": 76.9418,
            "speed_kmh": 32.0,
            "timestamp": (t_base + timedelta(seconds=30)).isoformat(),
            "sequence_number": 3,
        },
    )
    assert conflict.status_code == 409

    # Invalid coordinates & implausible jump -> QUARANTINED (cache remains seq 3)
    bad_coords = client.post(
        "/api/v1/gps/ingest",
        headers=headers,
        json={
            "bus_id": str(trip.bus_id),
            "trip_id": str(trip.id),
            "latitude": 125.0,
            "longitude": 76.94,
            "speed_kmh": 30.0,
            "timestamp": (t_base + timedelta(seconds=40)).isoformat(),
            "sequence_number": 4,
        },
    )
    assert bad_coords.status_code == 200
    assert bad_coords.json()["status"] == "QUARANTINED"

    jump = client.post(
        "/api/v1/gps/ingest",
        headers=headers,
        json={
            "bus_id": str(trip.bus_id),
            "trip_id": str(trip.id),
            "latitude": 13.0827,
            "longitude": 80.2707,
            "speed_kmh": 35.0,
            "timestamp": (t_base + timedelta(seconds=45)).isoformat(),
            "sequence_number": 5,
        },
    )
    assert jump.status_code == 200
    assert jump.json()["status"] == "QUARANTINED"
    assert get_latest_gps_from_cache(trip.id)["sequence_number"] == 3

    # Cache recovery from PostgreSQL after Redis eviction
    invalidate_trip_gps_cache(trip.id)
    assert get_latest_gps_from_cache(trip.id) is None
    recovered = get_latest_gps_with_fallback(trip.id, db_session)
    assert recovered is not None and recovered["sequence_number"] == 3

    _cleanup_active_trips(db_session)


def test_freshness_classifications() -> None:
    now = datetime.now(timezone.utc)
    assert compute_freshness(None, now)[0] == GpsFreshness.UNAVAILABLE
    assert compute_freshness(now - timedelta(seconds=10), now)[0] == GpsFreshness.LIVE
    assert compute_freshness(now - timedelta(seconds=60), now)[0] == GpsFreshness.STALE
    assert (
        compute_freshness(now - timedelta(seconds=240), now)[0]
        == GpsFreshness.EXTENDED_OUTAGE
    )
    assert (
        compute_freshness(now - timedelta(seconds=700), now)[0]
        == GpsFreshness.UNAVAILABLE
    )


def test_five_buses_concurrent_and_parent_authorisation_with_latency(
    client: TestClient, db_session: Session
) -> None:
    _cleanup_active_trips(db_session)
    admin_res = _login(client, "admin@ps10-demo.example", settings.SEED_ADMIN_PASSWORD)
    assert admin_res.status_code == 200
    a_csrf = admin_res.json()["csrf_token"]

    # Parent cannot access simulator controls
    _login(client, "parent1@ps10-demo.example", settings.SEED_PARENT_PASSWORD)
    assert client.get("/api/v1/admin/simulator/buses").status_code == 403

    # Admin starts all 5 buses concurrently
    admin_res = _login(client, "admin@ps10-demo.example", settings.SEED_ADMIN_PASSWORD)
    a_csrf = admin_res.json()["csrf_token"]
    buses = client.get("/api/v1/admin/simulator/buses").json()
    assert len(buses) == 5

    # CSRF protection enforced
    assert (
        client.post(
            "/api/v1/admin/simulator/trips/start",
            json={"schedule_id": buses[0]["schedules"][0]["id"]},
        ).status_code
        == 403
    )

    trip_ids: list[str] = []
    for b in buses:
        start_res = client.post(
            "/api/v1/admin/simulator/trips/start",
            headers={"X-CSRF-Token": a_csrf},
            json={"schedule_id": b["schedules"][0]["id"]},
        )
        assert start_res.status_code == 201
        trip_ids.append(start_res.json()["id"])

    # Step bus 1 and measure ingest-to-context latency
    t_start = pytime.perf_counter()
    step_res = client.post(
        f"/api/v1/admin/simulator/buses/{buses[0]['bus_id']}/step",
        headers={"X-CSRF-Token": a_csrf},
    )
    assert step_res.status_code == 200

    # Parent1 (assigned to BUS-01 & BUS-02) can read BUS-01 trip context, NOT BUS-03
    _login(client, "parent1@ps10-demo.example", settings.SEED_PARENT_PASSWORD)
    ctx_res = client.get(f"/api/v1/parent/trips/{trip_ids[0]}/context")
    latency_ms = (pytime.perf_counter() - t_start) * 1000.0
    assert ctx_res.status_code == 200
    assert ctx_res.json()["latest_gps"]["sequence_number"] >= 2
    assert latency_ms < 5000.0

    # Unauthorised trip (BUS-03 belongs to parent2) rejected on context & SSE stream
    assert client.get(f"/api/v1/parent/trips/{trip_ids[2]}/context").status_code == 403
    assert client.get(f"/api/v1/parent/trips/{trip_ids[2]}/stream").status_code == 403

    _cleanup_active_trips(db_session)
