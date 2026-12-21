"""Automated regression tests for Stage E3.1: Route-Specific Schedule Calibration."""

from __future__ import annotations

from datetime import datetime, time, timezone

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.ml.feature_contract import time_of_day_bucket
from app.ml.runtime_service import build_runtime_feature_row, runtime_ml_service
from app.models import (
    Schedule,
    ScheduleCalibrationAudit,
    ShiftType,
    Trip,
    TripStatus,
    TripStop,
    User,
)
from app.services.schedule_calibration import (
    calculate_segment_travel_seconds,
    select_segment_reference_speed,
)
from app.services.trip_service import create_trip_from_schedule


def _login(client: TestClient, email: str, password: str) -> str:
    res = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": password},
    )
    assert res.status_code == 200, res.text
    return client.cookies.get("ps10_csrf_token") or ""


def test_segment_travel_and_missing_stats_fallback() -> None:
    # 1000m at 36 km/h (10 m/s) == 100s -> clamped to min_duration_sec=120
    assert calculate_segment_travel_seconds(1000.0, 36.0, min_duration_sec=120) == 120
    # 14870m at 23.89 km/h (~6.636 m/s) == ~2241s
    sec = calculate_segment_travel_seconds(14870.0, 23.89, min_duration_sec=120)
    assert 2230 <= sec <= 2250

    speed, source, dwell = select_segment_reference_speed(
        {},
        route_code="RT-99",
        direction="MORNING",
        segment_idx=0,
        tod_bucket="MORNING_PEAK",
        fallback_speed_kmh=24.0,
    )
    assert speed == 24.0
    assert source == "FALLBACK_NORMAL_SPEED"
    assert dwell == 60


def test_schedule_calibration_preview_morning_evening_and_chronology(
    client: TestClient,
) -> None:
    # Parent must be rejected (403)
    _login(client, "parent1@ps10-demo.example", settings.SEED_PARENT_PASSWORD)
    assert (
        client.get("/api/v1/admin/schedules/calibration-preview").status_code == 403
    )

    _login(client, "admin@ps10-demo.example", settings.SEED_ADMIN_PASSWORD)
    r = client.get(
        "/api/v1/admin/schedules/calibration-preview?buffer_seconds_per_segment=30"
    )
    assert r.status_code == 200, r.text
    data = r.json()
    scheds = data["schedules"]
    assert len(scheds) == 10

    morning = [s for s in scheds if s["shift"] == "MORNING"]
    evening = [s for s in scheds if s["shift"] == "EVENING"]
    assert len(morning) == 5
    assert len(evening) == 5

    # Different routes receive different recommended morning departure times
    morning_deps = {s["recommended_departure_time"] for s in morning}
    assert len(morning_deps) >= 3

    for s in morning:
        # Morning backward scheduling preserves target school arrival (07:50:00)
        assert s["recommended_end_time"] == s["current_end_time"]
        assert s["end_diff_minutes"] == 0.0
        # Chronological stop order and destination dwell == 0
        segs = s["segments"]
        assert segs[-1]["is_destination"] is True
        assert segs[-1]["dwell_seconds"] == 0
        assert all(seg["buffer_seconds"] == 30 for seg in segs)
        for i in range(len(segs) - 1):
            assert segs[i]["recommended_arrival_time"] < segs[i + 1]["recommended_arrival_time"]

    for s in evening:
        # Evening forward scheduling preserves school departure (15:30:00) and 5 drop-off stops
        assert s["recommended_departure_time"] == s["current_departure_time"]
        assert s["departure_diff_minutes"] == 0.0
        assert len(s["segments"]) == 5


def test_schedule_calibration_apply_protects_active_and_historical_trips(
    client: TestClient, db_session: Session
) -> None:
    admin = db_session.scalar(
        select(User).where(User.email == "admin@ps10-demo.example")
    )
    sched = db_session.scalar(
        select(Schedule)
        .where(Schedule.schedule_code == "SCH-AM-02")
        .limit(1)
    )
    assert admin is not None and sched is not None

    # Create an active trip BEFORE calibration so its TripStop snapshot is recorded
    trip = create_trip_from_schedule(
        db_session,
        school_id=admin.school_id,
        schedule_id=sched.id,
        service_date=datetime.now(timezone.utc).date(),
        actor_user_id=admin.id,
        request_id="test-e3-1-active-snapshot",
        auto_start=True,
        simulation_mode="DEMONSTRATION",
    )
    orig_trip_stops = [
        (ts.stop_id, ts.scheduled_arrival_at)
        for ts in db_session.scalars(
            select(TripStop)
            .where(TripStop.trip_id == trip.id)
            .order_by(TripStop.stop_sequence)
        ).all()
    ]
    orig_dep = sched.departure_time
    orig_stop_times = {ss.stop_id: ss.planned_arrival_time for ss in sched.schedule_stops}

    csrf = _login(client, "admin@ps10-demo.example", settings.SEED_ADMIN_PASSWORD)

    try:
        # confirm_apply=false must fail with 400
        r_no_confirm = client.post(
            "/api/v1/admin/schedules/calibration-apply",
            json={"schedule_ids": [str(sched.id)], "confirm_apply": False},
            headers={"X-CSRF-Token": csrf},
        )
        assert r_no_confirm.status_code == 400

        # Apply with confirmation
        r_apply = client.post(
            "/api/v1/admin/schedules/calibration-apply",
            json={
                "schedule_ids": [str(sched.id)],
                "buffer_seconds_per_segment": 30,
                "confirm_apply": True,
            },
            headers={"X-CSRF-Token": csrf},
        )
        assert r_apply.status_code == 200, r_apply.text
        body = r_apply.json()
        assert body["applied_count"] == 1
        assert body["active_trips_unaffected"] >= 1

        # Existing active trip TripStop snapshots must remain untouched
        db_session.expire_all()
        after_trip_stops = [
            (ts.stop_id, ts.scheduled_arrival_at)
            for ts in db_session.scalars(
                select(TripStop)
                .where(TripStop.trip_id == trip.id)
                .order_by(TripStop.stop_sequence)
            ).all()
        ]
        assert after_trip_stops == orig_trip_stops

        # Audit row must record previous departure time
        audit = db_session.scalar(
            select(ScheduleCalibrationAudit)
            .where(ScheduleCalibrationAudit.schedule_id == sched.id)
            .order_by(ScheduleCalibrationAudit.created_at.desc())
        )
        assert audit is not None
        assert audit.previous_departure_time == orig_dep
    finally:
        # Restore original schedule times & cancel test trip so DB stays clean
        sched_restore = db_session.scalar(
            select(Schedule).where(Schedule.id == sched.id)
        )
        if sched_restore is not None:
            sched_restore.departure_time = orig_dep
            for ss in sched_restore.schedule_stops:
                if ss.stop_id in orig_stop_times:
                    ss.planned_arrival_time = orig_stop_times[ss.stop_id]
        trip_restore = db_session.scalar(select(Trip).where(Trip.id == trip.id))
        if trip_restore is not None:
            trip_restore.status = TripStatus.CANCELLED
        db_session.commit()


def test_ml_feature_and_demonstration_clock_consistency_after_calibration() -> None:
    # Calibrated morning departure around 06:25 IST remains in MORNING_PEAK
    assert time_of_day_bucket(6) == "MORNING_PEAK"
    assert time_of_day_bucket(7) == "MORNING_PEAK"
    assert time_of_day_bucket(15) == "EVENING_PEAK"

    runtime_ml_service.ensure_loaded()
    obs_ts = datetime(2026, 12, 21, 0, 55, 0, tzinfo=timezone.utc)  # 06:25 IST
    feat, baseline_sec, prog_m = build_runtime_feature_row(
        route_code="RT-02",
        direction="MORNING",
        obs_lat=11.0168,
        obs_lon=76.9558,
        obs_speed_kmh=24.0,
        recent_speeds_kmh=[24.0],
        obs_timestamp=obs_ts,
        actual_departure=obs_ts,
        scheduled_departure=obs_ts,
        target_stop_order=1,
        target_stop_distance_m=14870.0,
        waypoints=[(11.0168, 76.9558), (11.07, 77.09)],
        cumulative_distances_m=[0.0, 14870.0],
        stop_waypoint_indices=[0, 1],
        stats_lookup=runtime_ml_service.segment_stats,
    )
    assert len(feat) == 14
    assert feat["hour_of_day"] == 6
    assert abs(feat["schedule_deviation_sec"]) < 5.0
    assert baseline_sec > 0.0
    assert prog_m >= 0.0
