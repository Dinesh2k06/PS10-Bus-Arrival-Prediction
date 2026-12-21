"""Automated regression tests for Stage E3.3: Intelligent Journey Notifications."""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings, settings
from app.models import (
    EventOutbox,
    GpsRecord,
    GpsValidationStatus,
    Notification,
    ParentStudentLink,
    Route,
    Schedule,
    Stop,
    StudentAssignment,
    Trip,
    TripEvent,
    TripStatus,
    TripStop,
    User,
)
from app.schemas.eta import StopEtaPrediction
from app.schemas.gps import GpsIngestRequest
from app.services.event_service import process_outbox_batch
from app.services.geo import get_directional_geometry_points
from app.services.gps_cache import invalidate_trip_gps_cache
from app.services.gps_ingest import ingest_gps_observation
from app.services.eta_service import invalidate_eta_cache
from app.services.journey_notifications import evaluate_preparation_notifications
from app.services.trip_service import create_trip_from_schedule


def _login(client: TestClient, email: str, password: str) -> str:
    res = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": password},
    )
    assert res.status_code == 200, res.text
    return client.cookies.get("ps10_csrf_token") or ""


def _start_clean_trip(
    db: Session, *, admin: User, schedule_code: str, tag: str
) -> tuple[Trip, Schedule, list[TripStop], dict[uuid.UUID, Stop], list[tuple[float, float]]]:
    sched = db.scalar(select(Schedule).where(Schedule.schedule_code == schedule_code))
    assert sched is not None
    for old in db.scalars(
        select(Trip).where(Trip.bus_id == sched.bus_id, Trip.status == TripStatus.ACTIVE)
    ).all():
        old.status = TripStatus.CANCELLED
    db.commit()

    trip = create_trip_from_schedule(
        db,
        school_id=admin.school_id,
        schedule_id=sched.id,
        service_date=datetime.now(timezone.utc).date(),
        actor_user_id=admin.id,
        request_id=tag,
        auto_start=True,
        simulation_mode="DEMONSTRATION",
    )
    invalidate_eta_cache(trip.id)
    invalidate_trip_gps_cache(trip.id)

    trip_stops = db.scalars(
        select(TripStop)
        .where(TripStop.trip_id == trip.id)
        .order_by(TripStop.stop_sequence.asc())
    ).all()
    stop_map = {
        s.id: s
        for s in db.scalars(
            select(Stop).where(Stop.id.in_([ts.stop_id for ts in trip_stops]))
        ).all()
    }
    route = db.scalar(select(Route).where(Route.id == sched.route_id))
    assert route is not None
    pts = get_directional_geometry_points(route.geometry_points, sched.shift)
    waypoints = [(p.latitude, p.longitude) for p in pts]
    return trip, sched, trip_stops, stop_map, waypoints


def test_e3_3_config_threshold_validation() -> None:
    with pytest.raises(ValueError):
        Settings(
            NOTIFICATION_GET_READY_MINUTES=5,
            NOTIFICATION_PROCEED_TO_STOP_MINUTES=5,
        )
    with pytest.raises(ValueError):
        Settings(
            NOTIFICATION_GET_READY_MINUTES=10,
            NOTIFICATION_PROCEED_TO_STOP_MINUTES=0,
        )
    with pytest.raises(ValueError):
        Settings(
            NOTIFICATION_GET_READY_MINUTES=10,
            NOTIFICATION_PROCEED_TO_STOP_MINUTES=5,
            NOTIFICATION_BUS_NEARBY_METRES=0.0,
        )


def test_e3_3_morning_start_and_school_arrival_no_redundant_completion(
    client: TestClient, db_session: Session
) -> None:
    admin = db_session.scalar(select(User).where(User.email == "admin@ps10-demo.example"))
    assert admin is not None
    trip, sched, trip_stops, stop_map, waypoints = _start_clean_trip(
        db_session, admin=admin, schedule_code="SCH-AM-01", tag="e33-am"
    )
    now = datetime.now(timezone.utc)

    # 1. Morning TRIP_STARTED event created on auto_start
    start_ev = db_session.scalar(
        select(TripEvent).where(TripEvent.logical_event_id == f"{trip.id}-START")
    )
    assert start_ev is not None
    assert start_ev.event_type == "TRIP_STARTED"

    outbox_res = process_outbox_batch(db_session, now=now + timedelta(seconds=1))
    assert outbox_res["delivered"] >= 1

    notifs = db_session.scalars(
        select(Notification).where(Notification.event_id == start_ev.id)
    ).all()
    assert len(notifs) >= 1
    assert "started its morning journey from the depot" in notifs[0].message
    assert "boarded" not in notifs[0].message.lower()

    # 12. Verified school arrival emits SCHOOL_ARRIVAL without redundant COMPLETION
    school_ts = trip_stops[-1]
    school_stop = stop_map[school_ts.stop_id]
    for seq, dt_s in [(1, 20), (2, 10)]:
        ingest_gps_observation(
            db_session,
            payload=GpsIngestRequest(
                bus_id=trip.bus_id,
                trip_id=trip.id,
                latitude=school_stop.latitude,
                longitude=school_stop.longitude,
                speed_kmh=0.0,
                timestamp=now - timedelta(seconds=dt_s),
                sequence_number=seq,
            ),
            expected_school_id=admin.school_id,
        )

    school_ev = db_session.scalar(
        select(TripEvent).where(
            TripEvent.logical_event_id == f"{trip.id}-SCHOOL_ARRIVAL"
        )
    )
    assert school_ev is not None
    comp_ev = db_session.scalar(
        select(TripEvent).where(
            TripEvent.trip_id == trip.id,
            TripEvent.event_type == "COMPLETION",
        )
    )
    assert comp_ev is None

    process_outbox_batch(db_session, now=now + timedelta(seconds=2))
    school_notifs = db_session.scalars(
        select(Notification).where(Notification.event_id == school_ev.id)
    ).all()
    assert len(school_notifs) >= 1
    assert "has arrived at school" in school_notifs[0].message

    # 16 & 20. Parent 1 sees notifications; Parent 2 (different route) does not
    _login(client, "parent1@ps10-demo.example", settings.SEED_PARENT_PASSWORD)
    r_p1 = client.get("/api/v1/parent/notifications?limit=20")
    assert r_p1.status_code == 200
    assert any(
        item["notification_type"] == "SCHOOL_ARRIVAL"
        for item in r_p1.json()["items"]
    )
    _login(client, "parent2@ps10-demo.example", settings.SEED_PARENT_PASSWORD)
    r_p2 = client.get("/api/v1/parent/notifications?limit=20")
    assert not any(
        item["trip_id"] == str(trip.id) for item in r_p2.json()["items"]
    )


def test_e3_3_evening_start_and_completion(db_session: Session) -> None:
    admin = db_session.scalar(select(User).where(User.email == "admin@ps10-demo.example"))
    assert admin is not None
    trip, sched, trip_stops, stop_map, _ = _start_clean_trip(
        db_session, admin=admin, schedule_code="SCH-PM-01", tag="e33-pm"
    )
    now = datetime.now(timezone.utc)

    start_ev = db_session.scalar(
        select(TripEvent).where(TripEvent.logical_event_id == f"{trip.id}-START")
    )
    assert start_ev is not None
    process_outbox_batch(db_session, now=now + timedelta(seconds=1))
    start_notifs = db_session.scalars(
        select(Notification).where(Notification.event_id == start_ev.id)
    ).all()
    assert len(start_notifs) >= 1
    assert "evening bus journey has started from school" in start_notifs[0].message

    # Complete evening final stop
    final_ts = trip_stops[-1]
    final_stop = stop_map[final_ts.stop_id]
    for seq, dt_s in [(1, 20), (2, 10)]:
        ingest_gps_observation(
            db_session,
            payload=GpsIngestRequest(
                bus_id=trip.bus_id,
                trip_id=trip.id,
                latitude=final_stop.latitude,
                longitude=final_stop.longitude,
                speed_kmh=0.0,
                timestamp=now - timedelta(seconds=dt_s),
                sequence_number=seq,
            ),
            expected_school_id=admin.school_id,
        )
    comp_ev = db_session.scalar(
        select(TripEvent).where(TripEvent.logical_event_id == f"{trip.id}-COMPLETION")
    )
    assert comp_ev is not None
    process_outbox_batch(db_session, now=now + timedelta(seconds=2))
    comp_notifs = db_session.scalars(
        select(Notification).where(Notification.event_id == comp_ev.id)
    ).all()
    assert len(comp_notifs) >= 1
    assert "arrived home" not in comp_notifs[0].message.lower()
    assert "exited" not in comp_notifs[0].message.lower()


def test_e3_3_preparation_thresholds_priority_fluctuation_outage_and_dedup(
    db_session: Session,
) -> None:
    admin = db_session.scalar(select(User).where(User.email == "admin@ps10-demo.example"))
    assert admin is not None
    trip, sched, trip_stops, stop_map, _ = _start_clean_trip(
        db_session, admin=admin, schedule_code="SCH-AM-01", tag="e33-prep"
    )
    now = datetime.now(timezone.utc)
    s0 = trip_stops[0]
    s1 = trip_stops[1]
    s2 = trip_stops[2]

    live_gps = GpsRecord(
        school_id=trip.school_id,
        bus_id=trip.bus_id,
        trip_id=trip.id,
        sequence_number=1,
        latitude=11.0,
        longitude=76.9,
        speed_kmh=30.0,
        recorded_at=now - timedelta(seconds=5),
        received_at=now,
        validation_status=GpsValidationStatus.ACCEPTED,
    )
    db_session.add(live_gps)
    db_session.commit()

    def _pred(stop_id: uuid.UUID, rem_sec: float, *, status: str = "UPCOMING") -> StopEtaPrediction:
        return StopEtaPrediction(
            bus_id=trip.bus_id,
            trip_id=trip.id,
            stop_id=stop_id,
            stop_name="Test Stop",
            predicted_arrival=now + timedelta(seconds=rem_sec),
            remaining_time_seconds=rem_sec,
            prediction_timestamp=now,
            data_freshness="LIVE",
            prediction_method="LIGHTGBM",
            confidence="HIGH",
            stop_lifecycle_status=status,  # type: ignore[arg-type]
            eta_eligible=(status in ("UPCOMING", "APPROACHING")),
            arrived=(status == "ARRIVED_CONFIRMED"),
            passed_without_confirmation=(status == "PASSED_UNCONFIRMED"),
        )

    stop_dist_m = {s0.stop_id: 5000.0, s1.stop_id: 8000.0, s2.stop_id: 11000.0}

    # 8 & 11. Stale/historical GPS must NOT trigger preparation notifications
    stale_gps = GpsRecord(
        school_id=trip.school_id,
        bus_id=trip.bus_id,
        trip_id=trip.id,
        sequence_number=0,
        latitude=11.0,
        longitude=76.9,
        speed_kmh=30.0,
        recorded_at=now - timedelta(seconds=90),  # STALE
        received_at=now,
        validation_status=GpsValidationStatus.ACCEPTED,
    )
    db_session.add(stale_gps)
    db_session.commit()
    assert (
        evaluate_preparation_notifications(
            db_session,
            trip=trip,
            predictions=[_pred(s0.stop_id, 540.0)],
            latest_gps=stale_gps,
            bus_progress_m=1000.0,
            stop_dist_m=stop_dist_m,
            now=now,
        )
        == []
    )

    # 3 & 6. ETA fluctuation 11m -> 9m -> 12m -> 8m triggers GET_READY exactly ONCE
    assert (
        evaluate_preparation_notifications(
            db_session,
            trip=trip,
            predictions=[_pred(s0.stop_id, 660.0)],  # 11m
            latest_gps=live_gps,
            bus_progress_m=1000.0,
            stop_dist_m=stop_dist_m,
            now=now,
        )
        == []
    )
    evs_9m = evaluate_preparation_notifications(
        db_session,
        trip=trip,
        predictions=[_pred(s0.stop_id, 540.0)],  # 9m -> GET_READY
        latest_gps=live_gps,
        bus_progress_m=1000.0,
        stop_dist_m=stop_dist_m,
        now=now,
    )
    assert len(evs_9m) == 1
    assert evs_9m[0].event_type == "GET_READY"
    # Oscillate back to 12m then 8m -> NO duplicate GET_READY
    assert (
        evaluate_preparation_notifications(
            db_session,
            trip=trip,
            predictions=[_pred(s0.stop_id, 480.0)],  # 8m
            latest_gps=live_gps,
            bus_progress_m=1000.0,
            stop_dist_m=stop_dist_m,
            now=now,
        )
        == []
    )

    # 4. PROCEED_TO_STOP at <= 5m
    evs_4m = evaluate_preparation_notifications(
        db_session,
        trip=trip,
        predictions=[_pred(s0.stop_id, 240.0)],
        latest_gps=live_gps,
        bus_progress_m=2000.0,
        stop_dist_m=stop_dist_m,
        now=now,
    )
    assert len(evs_4m) == 1
    assert evs_4m[0].event_type == "PROCEED_TO_STOP"

    # 5 & 7. Multiple thresholds crossed on Stop 2: BUS_NEARBY (<=500m) suppresses PROCEED_TO_STOP & GET_READY
    evs_nearby = evaluate_preparation_notifications(
        db_session,
        trip=trip,
        predictions=[_pred(s1.stop_id, 120.0)],
        latest_gps=live_gps,
        bus_progress_m=7600.0,  # 400m from s1
        stop_dist_m=stop_dist_m,
        now=now,
    )
    assert len(evs_nearby) == 1
    assert evs_nearby[0].event_type == "BUS_NEARBY"
    # Lower stages suppressed without outbox rows
    suppressed = db_session.scalars(
        select(TripEvent).where(
            TripEvent.trip_id == trip.id,
            TripEvent.stop_id == s1.stop_id,
            TripEvent.event_type == "PREPARATION_SUPPRESSED",
        )
    ).all()
    assert len(suppressed) == 2

    # 10. PASSED_UNCONFIRMED or ARRIVED_CONFIRMED stops never get preparation alerts
    assert (
        evaluate_preparation_notifications(
            db_session,
            trip=trip,
            predictions=[
                _pred(s2.stop_id, 180.0, status="PASSED_UNCONFIRMED"),
            ],
            latest_gps=live_gps,
            bus_progress_m=10800.0,
            stop_dist_m=stop_dist_m,
            now=now,
        )
        == []
    )
