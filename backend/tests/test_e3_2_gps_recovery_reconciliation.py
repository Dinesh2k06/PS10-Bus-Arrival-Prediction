"""Comprehensive regression tests for Stage E3.2: GPS Recovery & Stop Reconciliation."""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.ml.feature_contract import project_gps_onto_route
from app.models import (
    GpsRecord,
    GpsValidationStatus,
    Notification,
    Route,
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
    invalidate_eta_cache,
)
from app.services.event_service import process_outbox_batch
from app.services.geo import get_directional_geometry_points, haversine_km
from app.services.gps_cache import (
    get_latest_gps_with_fallback,
    invalidate_trip_gps_cache,
)
from app.services.gps_ingest import ingest_gps_observation
from app.services.journey_service import build_smart_journey
from app.services.stop_reconciliation import reconcile_trip_stops_from_gps_history
from app.services.trip_service import create_trip_from_schedule


def _login(client: TestClient, email: str, password: str) -> str:
    res = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": password},
    )
    assert res.status_code == 200, res.text
    return client.cookies.get("ps10_csrf_token") or ""


def _fresh_demo_trip(
    db: Session, *, admin: User, schedule_code: str, tag: str
) -> tuple[Trip, Schedule, list[TripStop], dict[uuid.UUID, Stop], list[tuple[float, float]]]:
    sched = db.scalar(
        select(Schedule).where(Schedule.schedule_code == schedule_code)
    )
    assert sched is not None
    # Cancel any existing active trip on this bus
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


def test_e3_2_outage_before_stop_recovery_before_stop_and_after_passing_stop(
    client: TestClient, db_session: Session
) -> None:
    admin = db_session.scalar(select(User).where(User.email == "admin@ps10-demo.example"))
    assert admin is not None
    trip, sched, trip_stops, stop_map, waypoints = _fresh_demo_trip(
        db_session, admin=admin, schedule_code="SCH-AM-01", tag="e32-1"
    )
    now = datetime.now(timezone.utc)
    s0 = stop_map[trip_stops[0].stop_id]
    s1 = stop_map[trip_stops[1].stop_id]
    s2 = stop_map[trip_stops[2].stop_id]

    # 1. GPS outage before Stop 1 (only origin point ingested, then disconnect)
    ingest_gps_observation(
        db_session,
        payload=GpsIngestRequest(
            bus_id=trip.bus_id,
            trip_id=trip.id,
            latitude=waypoints[0][0],
            longitude=waypoints[0][1],
            speed_kmh=30.0,
            timestamp=now - timedelta(seconds=1200),
            sequence_number=1,
        ),
        expected_school_id=admin.school_id,
    )

    # 2. Recovery BEFORE reaching Stop 1: Stop 1 stays UPCOMING with valid ETA
    mid_wp = waypoints[1]
    ingest_gps_observation(
        db_session,
        payload=GpsIngestRequest(
            bus_id=trip.bus_id,
            trip_id=trip.id,
            latitude=mid_wp[0],
            longitude=mid_wp[1],
            speed_kmh=28.0,
            timestamp=now - timedelta(seconds=900),
            sequence_number=2,
        ),
        expected_school_id=admin.school_id,
    )
    etas_before = compute_and_store_trip_etas(
        db_session,
        trip=trip,
        now=now - timedelta(seconds=895),
        persist_rows=False,
    )
    assert etas_before[0].stop_lifecycle_status in ("UPCOMING", "APPROACHING")
    assert etas_before[0].eta_eligible is True
    assert etas_before[0].predicted_arrival is not None

    # 3 & 5 & 6 & 20. Multiple stops crossed during single GPS outage WITHOUT arrival dwell:
    # Bus moves past Stop 1 and Stop 2 (to Stop 3) with realistic elapsed times
    s2_wp_idx = min(
        range(len(waypoints)),
        key=lambda i: haversine_km(s2.latitude, s2.longitude, waypoints[i][0], waypoints[i][1]),
    )
    t_past_1 = now - timedelta(seconds=300)
    t_past_2 = now - timedelta(seconds=20)
    for seq, (ts_obs, lat, lon) in enumerate(
        [
            (t_past_1, waypoints[s2_wp_idx][0], waypoints[s2_wp_idx][1]),
            (t_past_2, waypoints[min(len(waypoints) - 1, s2_wp_idx + 1)][0], waypoints[min(len(waypoints) - 1, s2_wp_idx + 1)][1]),
        ],
        start=3,
    ):
        res_p = ingest_gps_observation(
            db_session,
            payload=GpsIngestRequest(
                bus_id=trip.bus_id,
                trip_id=trip.id,
                latitude=lat,
                longitude=lon,
                speed_kmh=32.0,
                timestamp=ts_obs,
                sequence_number=seq,
            ),
            expected_school_id=admin.school_id,
        )
        assert res_p.validation_status == GpsValidationStatus.ACCEPTED

    db_session.refresh(trip_stops[0])
    db_session.refresh(trip_stops[1])
    # Both Stop 1 and Stop 2 crossed in one outage -> PASSED_UNCONFIRMED, actual_arrival_at stays None
    assert trip_stops[0].lifecycle_status == "PASSED_UNCONFIRMED"
    assert trip_stops[1].lifecycle_status == "PASSED_UNCONFIRMED"
    assert trip_stops[0].actual_arrival_at is None
    assert trip_stops[1].actual_arrival_at is None

    # 6 & 8. No ETA for passed stops; final destination stop retains valid ETA
    etas_after = compute_and_store_trip_etas(db_session, trip=trip, now=now, persist_rows=False)
    assert etas_after[0].stop_lifecycle_status == "PASSED_UNCONFIRMED"
    assert etas_after[0].eta_eligible is False
    assert etas_after[0].predicted_arrival is None
    assert etas_after[0].delay_flag is None
    assert etas_after[1].eta_eligible is False
    assert etas_after[-1].eta_eligible is True
    assert etas_after[-1].predicted_arrival is not None
    # 16. State revision is monotonic
    assert etas_after[0].state_revision >= 4

    # 17. Browser refresh after passing stop (context + journey endpoints)
    _login(client, "parent1@ps10-demo.example", settings.SEED_PARENT_PASSWORD)
    ctx_res = client.get(f"/api/v1/parent/trips/{trip.id}/context")
    assert ctx_res.status_code == 200
    ctx_etas = ctx_res.json()["etas"]
    assert ctx_etas[0]["stop_lifecycle_status"] == "PASSED_UNCONFIRMED"
    assert ctx_etas[0]["eta_eligible"] is False

    j_res = client.get(f"/api/v1/parent/trips/{trip.id}/journey")
    assert j_res.status_code == 200
    j_pts = j_res.json()["route_points"]
    s0_pt = next(p for p in j_pts if p["point_id"] == str(s0.id))
    assert s0_pt["status"] == "PASSED"

    # 18. Service restart reconciliation (clear Redis caches, recompute from DB)
    invalidate_eta_cache(trip.id)
    invalidate_trip_gps_cache(trip.id)
    etas_restarted = compute_and_store_trip_etas(
        db_session, trip=trip, now=now, persist_rows=False
    )
    assert etas_restarted[0].stop_lifecycle_status == "PASSED_UNCONFIRMED"
    assert etas_restarted[0].eta_eligible is False


def test_e3_2_buffered_history_confirms_arrival_with_historical_timestamp_and_dedup(
    client: TestClient, db_session: Session
) -> None:
    admin = db_session.scalar(select(User).where(User.email == "admin@ps10-demo.example"))
    assert admin is not None
    trip, sched, trip_stops, stop_map, waypoints = _fresh_demo_trip(
        db_session, admin=admin, schedule_code="SCH-AM-01", tag="e32-2"
    )
    now = datetime.now(timezone.utc)
    s0 = stop_map[trip_stops[0].stop_id]

    # 4 & 9 & 10 & 11. Buffered history during outage:
    # First ingest a LATER observation beyond Stop 1 (out-of-order arrival),
    # then ingest historical buffered observations at Stop 1 (2 consecutive <= 50m & <= 5 km/h),
    # plus a duplicate observation!
    hist_t1 = now - timedelta(seconds=600)
    hist_t2 = now - timedelta(seconds=590)
    later_t = now - timedelta(seconds=20)

    # Later observation first (seq 3)
    s0_wp_idx = min(
        range(len(waypoints)),
        key=lambda i: haversine_km(s0.latitude, s0.longitude, waypoints[i][0], waypoints[i][1]),
    )
    past_idx = min(len(waypoints) - 1, s0_wp_idx + 2)
    ingest_gps_observation(
        db_session,
        payload=GpsIngestRequest(
            bus_id=trip.bus_id,
            trip_id=trip.id,
            latitude=waypoints[past_idx][0],
            longitude=waypoints[past_idx][1],
            speed_kmh=30.0,
            timestamp=later_t,
            sequence_number=3,
        ),
        expected_school_id=admin.school_id,
    )
    db_session.refresh(trip_stops[0])
    assert trip_stops[0].lifecycle_status == "PASSED_UNCONFIRMED"

    # Out-of-order historical buffered observations at Stop 1 (seq 1 and seq 2)
    for seq, ts_obs in [(1, hist_t1), (2, hist_t2)]:
        res = ingest_gps_observation(
            db_session,
            payload=GpsIngestRequest(
                bus_id=trip.bus_id,
                trip_id=trip.id,
                latitude=s0.latitude,
                longitude=s0.longitude,
                speed_kmh=2.0,
                timestamp=ts_obs,
                sequence_number=seq,
            ),
            expected_school_id=admin.school_id,
        )
        # Must NOT overwrite latest verified GPS in Redis
        assert res.cache_updated is False

    # Duplicate buffered GPS record must be ignored
    dup_res = ingest_gps_observation(
        db_session,
        payload=GpsIngestRequest(
            bus_id=trip.bus_id,
            trip_id=trip.id,
            latitude=s0.latitude,
            longitude=s0.longitude,
            speed_kmh=2.0,
            timestamp=hist_t2,
            sequence_number=2,
        ),
        expected_school_id=admin.school_id,
    )
    assert dup_res.status == "DUPLICATE_IGNORED"

    # Verify Stop 1 was reconciled to ARRIVED_CONFIRMED with actual historical timestamp
    db_session.refresh(trip_stops[0])
    assert trip_stops[0].lifecycle_status == "ARRIVED_CONFIRMED"
    assert trip_stops[0].actual_arrival_at is not None
    assert abs((trip_stops[0].actual_arrival_at - hist_t2).total_seconds()) < 1.0
    assert trip_stops[0].reconciled_from_gps_outage is True

    # Latest GPS in cache must still be seq 3 (not overwritten by older seq 1/2)
    latest_snap = get_latest_gps_with_fallback(trip.id, db_session)
    assert latest_snap is not None
    assert latest_snap["sequence_number"] == 3

    # 7. No ETA inference for confirmed arrival
    etas = compute_and_store_trip_etas(db_session, trip=trip, now=now, persist_rows=False)
    assert etas[0].stop_lifecycle_status == "ARRIVED_CONFIRMED"
    assert etas[0].eta_eligible is False
    assert etas[0].arrived is True

    # 14 & 15. Parent notification deduplication & cross-parent privacy
    outbox = process_outbox_batch(db_session, now=now + timedelta(seconds=1))
    assert outbox["delivered"] >= 1
    _login(client, "parent2@ps10-demo.example", settings.SEED_PARENT_PASSWORD)
    assert client.get(f"/api/v1/parent/trips/{trip.id}/context").status_code == 403


def test_e3_2_evening_journey_and_final_destination_outage_handling(
    db_session: Session,
) -> None:
    admin = db_session.scalar(select(User).where(User.email == "admin@ps10-demo.example"))
    assert admin is not None
    # 13. Evening journey
    trip, sched, trip_stops, stop_map, waypoints = _fresh_demo_trip(
        db_session, admin=admin, schedule_code="SCH-PM-01", tag="e32-3"
    )
    now = datetime.now(timezone.utc)
    final_ts = trip_stops[-1]
    final_stop = stop_map[final_ts.stop_id]

    # 19. GPS outage at final destination WITHOUT 2-tick arrival dwell -> NOT fabricated COMPLETED
    ingest_gps_observation(
        db_session,
        payload=GpsIngestRequest(
            bus_id=trip.bus_id,
            trip_id=trip.id,
            latitude=final_stop.latitude,
            longitude=final_stop.longitude,
            speed_kmh=25.0,  # moving too fast for confirmed stop arrival
            timestamp=now - timedelta(seconds=120),
            sequence_number=1,
        ),
        expected_school_id=admin.school_id,
    )
    db_session.refresh(trip)
    assert trip.status == TripStatus.ACTIVE

    # Now provide 2 valid consecutive historical observations at destination <= 5 km/h
    for seq, dt_s in [(2, 90), (3, 80)]:
        ingest_gps_observation(
            db_session,
            payload=GpsIngestRequest(
                bus_id=trip.bus_id,
                trip_id=trip.id,
                latitude=final_stop.latitude,
                longitude=final_stop.longitude,
                speed_kmh=1.0,
                timestamp=now - timedelta(seconds=dt_s),
                sequence_number=seq,
            ),
            expected_school_id=admin.school_id,
        )

    db_session.refresh(trip)
    db_session.refresh(final_ts)
    assert final_ts.lifecycle_status == "ARRIVED_CONFIRMED"
    assert trip.status == TripStatus.COMPLETED
    assert abs((final_ts.actual_arrival_at - (now - timedelta(seconds=80))).total_seconds()) < 1.0
