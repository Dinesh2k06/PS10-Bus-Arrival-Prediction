from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch
import uuid

from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.main import app
from app.ml.runtime_service import (
    RuntimeMlService,
    build_runtime_feature_row,
    runtime_ml_service,
)
from app.models import (
    EventOutbox,
    GpsRecord,
    GpsValidationStatus,
    Notification,
    Schedule,
    Stop,
    Trip,
    TripEvent,
    TripStatus,
    TripStop,
    User,
)
from app.schemas.gps import GpsIngestRequest
from app.services.eta_service import (
    compute_and_store_trip_etas,
    get_cached_trip_etas,
    invalidate_eta_cache,
)
from app.services.event_service import (
    evaluate_verified_arrival_and_completion,
    process_outbox_batch,
    record_delay_events_from_etas,
)
from app.services.gps_ingest import ingest_gps_observation
from app.services.trip_service import create_trip_from_schedule, transition_trip_status


def _login(client: TestClient, email: str, password: str) -> str:
    res = client.post(
        "/api/v1/auth/login", json={"email": email, "password": password}
    )
    assert res.status_code == 200
    return client.cookies.get("ps10_csrf_token", "")


def test_runtime_ml_loading_fallback_and_feature_parity() -> None:
    svc = RuntimeMlService()
    loaded = svc.initialize(Path(settings.ML_ARTIFACTS_DIR))
    assert loaded is True
    assert svc.is_ready is True
    assert svc.model_version == "v2.0.0-e1.1"

    bad_svc = RuntimeMlService()
    assert bad_svc.initialize(Path("/nonexistent/artifacts")) is False
    assert bad_svc.is_ready is False
    assert bad_svc.model_version is None
    assert bad_svc.load_error is not None

    # Parity check: build_runtime_feature_row produces 14 finite features
    now = datetime(2026, 12, 20, 2, 15, 0, tzinfo=timezone.utc)
    waypoints = [(11.01, 76.95), (11.02, 76.96), (11.03, 76.97)]
    cum_m = [0.0, 1560.0, 3120.0]
    feat, b_sec, prog_m = build_runtime_feature_row(
        route_code="RT-01",
        direction="MORNING",
        obs_lat=11.015,
        obs_lon=76.955,
        obs_speed_kmh=28.0,
        recent_speeds_kmh=[26.0, 28.0],
        obs_timestamp=now,
        actual_departure=now - timedelta(minutes=5),
        scheduled_departure=now - timedelta(minutes=5),
        target_stop_order=3,
        target_stop_distance_m=3120.0,
        waypoints=waypoints,
        cumulative_distances_m=cum_m,
        stop_waypoint_indices=[0, 1, 2],
        stats_lookup=svc.segment_stats,
    )
    assert len(feat) == 14
    assert b_sec >= 0.0
    assert prog_m > 0.0
    pred = svc.ensure_loaded().predict_one(feat)  # type: ignore[union-attr]
    assert pred >= 0.0


def _start_trip_for_test(db_session: Session, schedule: Schedule, req_id: str) -> Trip:
    from datetime import date

    db_session.query(GpsRecord).delete()
    db_session.query(Trip).delete()
    db_session.commit()
    return create_trip_from_schedule(
        db_session,
        school_id=schedule.school_id,
        schedule_id=schedule.id,
        service_date=date.today(),
        actor_user_id=None,
        request_id=req_id,
        auto_start=True,
    )


def test_eta_freshness_boundaries_anchored_fallback_and_late_protection(
    db_session: Session,
) -> None:
    schedule = db_session.scalar(
        select(Schedule).where(Schedule.schedule_code == "SCH-AM-01")
    )
    assert schedule is not None

    trip = _start_trip_for_test(db_session, schedule, "test-eta-1")
    invalidate_eta_cache(trip.id)
    runtime_ml_service.initialize(Path(settings.ML_ARTIFACTS_DIR))

    t0 = datetime.now(timezone.utc) - timedelta(seconds=10)
    trip_stops = db_session.scalars(
        select(TripStop)
        .where(TripStop.trip_id == trip.id)
        .order_by(TripStop.stop_sequence.asc())
    ).all()
    first_stop = db_session.scalar(
        select(Stop).where(Stop.id == trip_stops[0].stop_id)
    )
    assert first_stop is not None

    res = ingest_gps_observation(
        db_session,
        payload=GpsIngestRequest(
            bus_id=trip.bus_id,
            trip_id=trip.id,
            latitude=first_stop.latitude,
            longitude=first_stop.longitude,
            speed_kmh=30.0,
            timestamp=t0,
            sequence_number=1,
        ),
        expected_school_id=trip.school_id,
    )
    assert res.validation_status == GpsValidationStatus.ACCEPTED

    # LIVE (10s) -> LightGBM
    live_preds = compute_and_store_trip_etas(
        db_session, trip=trip, now=t0 + timedelta(seconds=10), persist_rows=False
    )
    assert len(live_preds) == len(trip_stops)
    assert live_preds[1].prediction_method == "LIGHTGBM"
    assert live_preds[1].data_freshness == "LIVE"

    # STALE (31s and 120s) -> HISTORICAL_FALLBACK anchored to t0
    stale_31 = compute_and_store_trip_etas(
        db_session, trip=trip, now=t0 + timedelta(seconds=31), persist_rows=False
    )
    stale_120 = compute_and_store_trip_etas(
        db_session, trip=trip, now=t0 + timedelta(seconds=120), persist_rows=False
    )
    assert stale_31[1].prediction_method == "HISTORICAL_FALLBACK"
    assert stale_31[1].data_freshness == "STALE"
    assert stale_120[1].data_freshness == "STALE"
    assert stale_31[1].predicted_arrival == stale_120[1].predicted_arrival

    # EXTENDED_OUTAGE (121s and 600s) -> LOW_CONFIDENCE_FALLBACK
    outage_121 = compute_and_store_trip_etas(
        db_session, trip=trip, now=t0 + timedelta(seconds=121), persist_rows=False
    )
    outage_600 = compute_and_store_trip_etas(
        db_session, trip=trip, now=t0 + timedelta(seconds=600), persist_rows=False
    )
    assert outage_121[1].prediction_method == "LOW_CONFIDENCE_FALLBACK"
    assert outage_121[1].data_freshness == "EXTENDED_OUTAGE"
    assert outage_600[1].data_freshness == "EXTENDED_OUTAGE"

    # UNAVAILABLE (601s) -> predicted_arrival is None
    unavail = compute_and_store_trip_etas(
        db_session, trip=trip, now=t0 + timedelta(seconds=601), persist_rows=False
    )
    assert unavail[1].prediction_method == "UNAVAILABLE"
    assert unavail[1].data_freshness == "UNAVAILABLE"
    assert unavail[1].predicted_arrival is None

    # Late older observation cannot overwrite newer cached state
    older_gps = GpsRecord(
        school_id=trip.school_id,
        bus_id=trip.bus_id,
        trip_id=trip.id,
        sequence_number=999,
        latitude=first_stop.latitude,
        longitude=first_stop.longitude,
        speed_kmh=25.0,
        recorded_at=t0 - timedelta(seconds=30),
        received_at=t0 + timedelta(seconds=5),
        validation_status=GpsValidationStatus.ACCEPTED,
    )
    db_session.add(older_gps)
    db_session.commit()
    late_res = compute_and_store_trip_etas(
        db_session, trip=trip, now=t0 + timedelta(seconds=15), source_gps=older_gps, persist_rows=False
    )
    assert late_res[1].observation_timestamp == t0

    transition_trip_status(
        db_session,
        trip=trip,
        new_status=TripStatus.CANCELLED,
        actor_user_id=None,
        request_id="cleanup-eta-1",
    )


def test_delay_threshold_verified_arrival_completion_and_outbox_retries(
    db_session: Session,
) -> None:
    schedule = db_session.scalar(
        select(Schedule).where(Schedule.schedule_code == "SCH-AM-02")
    )
    assert schedule is not None

    trip = _start_trip_for_test(db_session, schedule, "test-ev-1")
    invalidate_eta_cache(trip.id)
    trip_stops = db_session.scalars(
        select(TripStop)
        .where(TripStop.trip_id == trip.id)
        .order_by(TripStop.stop_sequence.asc())
    ).all()

    # Verify delay > 300s vs == 300s
    from app.schemas.eta import StopEtaPrediction

    now = datetime.now(timezone.utc)
    p_exact = StopEtaPrediction(
        bus_id=trip.bus_id,
        trip_id=trip.id,
        stop_id=trip_stops[0].stop_id,
        stop_name="Stop 1",
        prediction_timestamp=now,
        data_freshness="LIVE",
        prediction_method="LIGHTGBM",
        confidence="HIGH",
        delay_minutes=5.0,
        delay_flag=False,
    )
    p_over = StopEtaPrediction(
        bus_id=trip.bus_id,
        trip_id=trip.id,
        stop_id=trip_stops[1].stop_id,
        stop_name="Stop 2",
        prediction_timestamp=now,
        data_freshness="LIVE",
        prediction_method="LIGHTGBM",
        confidence="HIGH",
        delay_minutes=6.2,
        delay_flag=True,
    )
    evs1 = record_delay_events_from_etas(db_session, trip=trip, predictions=[p_exact, p_over], now=now)
    assert len(evs1) == 1
    assert evs1[0].logical_event_id == f"{trip.id}-{trip_stops[1].stop_id}-DELAY"

    # Duplicate delay prevention
    evs2 = record_delay_events_from_etas(db_session, trip=trip, predictions=[p_over], now=now)
    assert len(evs2) == 0

    # Arrival requires 2 consecutive qualifying LIVE GPS observations within 50m & <= 5 km/h
    s0 = db_session.scalar(select(Stop).where(Stop.id == trip_stops[0].stop_id))
    assert s0 is not None
    rec1 = GpsRecord(
        school_id=trip.school_id,
        bus_id=trip.bus_id,
        trip_id=trip.id,
        sequence_number=1,
        latitude=s0.latitude,
        longitude=s0.longitude,
        speed_kmh=2.0,
        recorded_at=now - timedelta(seconds=10),
        received_at=now - timedelta(seconds=10),
        validation_status=GpsValidationStatus.ACCEPTED,
    )
    db_session.add(rec1)
    db_session.commit()

    # Only 1 observation -> cannot confirm arrival; stale GPS -> cannot confirm arrival
    a_single, _ = evaluate_verified_arrival_and_completion(
        db_session, trip=trip, latest_gps=rec1, is_live_fresh=True
    )
    assert a_single is None

    rec2 = GpsRecord(
        school_id=trip.school_id,
        bus_id=trip.bus_id,
        trip_id=trip.id,
        sequence_number=2,
        latitude=s0.latitude,
        longitude=s0.longitude,
        speed_kmh=0.0,
        recorded_at=now,
        received_at=now,
        validation_status=GpsValidationStatus.ACCEPTED,
    )
    db_session.add(rec2)
    db_session.commit()

    a_stale, _ = evaluate_verified_arrival_and_completion(
        db_session, trip=trip, latest_gps=rec2, is_live_fresh=False
    )
    assert a_stale is None

    a_ok, comp_none = evaluate_verified_arrival_and_completion(
        db_session, trip=trip, latest_gps=rec2, is_live_fresh=True
    )
    assert a_ok is not None
    assert a_ok.logical_event_id == f"{trip.id}-{s0.id}-ARRIVAL"
    assert comp_none is None

    # Outbox retry failure -> 3 attempts then FAILED
    with patch(
        "app.services.event_service._authorised_parent_students_for_event",
        side_effect=RuntimeError("simulated transient error"),
    ):
        r1 = process_outbox_batch(db_session, now=now + timedelta(seconds=1))
        assert r1["retried"] >= 1
        r2 = process_outbox_batch(db_session, now=now + timedelta(seconds=10))
        assert r2["retried"] >= 1
        r3 = process_outbox_batch(db_session, now=now + timedelta(seconds=30))
        assert r3["failed"] >= 1

    failed_count = db_session.scalar(
        select(func.count(EventOutbox.id)).where(
            EventOutbox.delivery_status == "FAILED"
        )
    )
    assert (failed_count or 0) >= 1

    transition_trip_status(
        db_session,
        trip=trip,
        new_status=TripStatus.CANCELLED,
        actor_user_id=None,
        request_id="cleanup-ev-1",
    )


def test_parent_notifications_security_and_admin_eta_overview(
    client: TestClient,
    db_session: Session,
) -> None:
    schedule = db_session.scalar(
        select(Schedule).where(Schedule.schedule_code == "SCH-AM-01")
    )
    assert schedule is not None

    trip = _start_trip_for_test(db_session, schedule, "test-notif-1")
    trip_stops = db_session.scalars(
        select(TripStop)
        .where(TripStop.trip_id == trip.id)
        .order_by(TripStop.stop_sequence.asc())
    ).all()
    now = datetime.now(timezone.utc)

    from app.schemas.eta import StopEtaPrediction

    preds = [
        StopEtaPrediction(
            bus_id=trip.bus_id,
            trip_id=trip.id,
            stop_id=ts.stop_id,
            stop_name=f"Stop {ts.stop_sequence}",
            prediction_timestamp=now,
            data_freshness="LIVE",
            prediction_method="LIGHTGBM",
            confidence="HIGH",
            delay_minutes=8.0,
            delay_flag=True,
        )
        for ts in trip_stops
    ]
    record_delay_events_from_etas(db_session, trip=trip, predictions=preds, now=now)
    outbox_res = process_outbox_batch(db_session, now=now + timedelta(seconds=1))
    assert outbox_res["delivered"] >= 1

    # Parent 1 (linked to RT-01) can list & read; Parent 2 (RT-02) cannot access Parent 1's notification
    p1_csrf = _login(client, "parent1@ps10-demo.example", settings.SEED_PARENT_PASSWORD)
    n_res = client.get("/api/v1/parent/notifications")
    assert n_res.status_code == 200
    items = n_res.json()["items"]
    assert len(items) >= 1
    notif_id = items[0]["id"]

    read_res = client.post(
        f"/api/v1/parent/notifications/{notif_id}/read",
        headers={"X-CSRF-Token": p1_csrf},
    )
    assert read_res.status_code == 200
    assert read_res.json()["read_at"] is not None

    # Parent 2 cannot read or mark Parent 1's notification
    p2_csrf = _login(client, "parent2@ps10-demo.example", settings.SEED_PARENT_PASSWORD)
    deny_res = client.post(
        f"/api/v1/parent/notifications/{notif_id}/read",
        headers={"X-CSRF-Token": p2_csrf},
    )
    assert deny_res.status_code == 404

    _login(client, "admin@ps10-demo.example", settings.SEED_ADMIN_PASSWORD)
    ov_res = client.get("/api/v1/admin/eta/overview")
    assert ov_res.status_code == 200
    assert len(ov_res.json()["recent_events"]) >= 1

    transition_trip_status(
        db_session,
        trip=trip,
        new_status=TripStatus.CANCELLED,
        actor_user_id=None,
        request_id="cleanup-notif-1",
    )


def test_demonstration_mode_schedule_shift_and_midnight_rollover(
    db_session: Session,
) -> None:
    from datetime import date, time
    from zoneinfo import ZoneInfo

    ist = ZoneInfo("Asia/Kolkata")
    schedule_am = db_session.scalar(
        select(Schedule).where(Schedule.schedule_code == "SCH-AM-01")
    )
    assert schedule_am is not None
    orig_dep_time = schedule_am.departure_time

    db_session.query(GpsRecord).delete()
    db_session.query(Trip).delete()
    db_session.commit()

    # Start morning schedule in DEMONSTRATION mode (regardless of current wall-clock hour)
    demo_trip = create_trip_from_schedule(
        db_session,
        school_id=schedule_am.school_id,
        schedule_id=schedule_am.id,
        service_date=datetime.now(ist).date(),
        actor_user_id=None,
        request_id="test-demo-mode",
        auto_start=True,
        simulation_mode="DEMONSTRATION",
    )
    assert demo_trip.simulation_mode == "DEMONSTRATION"
    assert demo_trip.effective_departure_at is not None

    # Original schedule remains untouched
    db_session.refresh(schedule_am)
    assert schedule_am.departure_time == orig_dep_time

    demo_stops = db_session.scalars(
        select(TripStop)
        .where(TripStop.trip_id == demo_trip.id)
        .order_by(TripStop.stop_sequence.asc())
    ).all()
    assert len(demo_stops) >= 2
    # First stop arrival is shifted near effective_departure_at, not 7:15 AM if run at night
    diff_from_start = abs(
        (demo_stops[0].scheduled_arrival_at - demo_trip.effective_departure_at).total_seconds()
    )
    assert diff_from_start < 3600

    # Midnight rollover check in REAL_TIME mode
    from app.models import ScheduleStop

    first_ss = db_session.scalar(
        select(ScheduleStop)
        .where(ScheduleStop.schedule_id == schedule_am.id)
        .order_by(ScheduleStop.stop_sequence.asc())
    )
    assert first_ss is not None
    orig_ss_time = first_ss.planned_arrival_time
    try:
        first_ss.planned_arrival_time = time(0, 15)  # 00:15 < 07:10 => next day
        db_session.commit()

        transition_trip_status(
            db_session,
            trip=demo_trip,
            new_status=TripStatus.CANCELLED,
            actor_user_id=None,
            request_id="cleanup-demo-1",
        )
        rt_trip = create_trip_from_schedule(
            db_session,
            school_id=schedule_am.school_id,
            schedule_id=schedule_am.id,
            service_date=date(2026, 12, 20),
            actor_user_id=None,
            request_id="test-rollover",
            auto_start=True,
            simulation_mode="REAL_TIME",
        )
        rt_stops = db_session.scalars(
            select(TripStop)
            .where(TripStop.trip_id == rt_trip.id)
            .order_by(TripStop.stop_sequence.asc())
        ).all()
        assert rt_stops[0].scheduled_arrival_at.astimezone(ist).date() == date(2026, 12, 21)
        transition_trip_status(
            db_session,
            trip=rt_trip,
            new_status=TripStatus.CANCELLED,
            actor_user_id=None,
            request_id="cleanup-rollover",
        )
    finally:
        first_ss.planned_arrival_time = orig_ss_time
        db_session.commit()
