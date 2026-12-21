"""Chronological GPS history reconciliation and stop lifecycle management."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.core.config import settings
from app.ml.feature_contract import project_gps_onto_route
from app.models import (
    GpsRecord,
    GpsValidationStatus,
    Route,
    Schedule,
    ShiftType,
    Stop,
    Trip,
    TripEvent,
    TripStatus,
    TripStop,
)
from app.services.geo import get_directional_geometry_points, haversine_km

PASS_TOLERANCE_M = 150.0
LARGE_JUMP_PASS_TOLERANCE_M = 400.0
INTERSECTION_PROGRESS_TOLERANCE_M = 350.0
APPROACHING_DISTANCE_M = 500.0
OUTAGE_RECONCILE_AGE_SEC = 30.0


def _route_geometry_and_stop_distances(
    db: Session, trip: Trip
) -> tuple[list[tuple[float, float]], list[float], dict[uuid.UUID, Stop], dict[uuid.UUID, float]]:
    schedule = db.scalar(
        select(Schedule)
        .where(Schedule.id == trip.schedule_id)
        .options(joinedload(Schedule.route).joinedload(Route.geometry_points))
    )
    if schedule is None or not schedule.route.geometry_points:
        return [], [], {}, {}

    pts = get_directional_geometry_points(
        schedule.route.geometry_points, schedule.shift
    )
    waypoints = [(g.latitude, g.longitude) for g in pts]
    cum_m = [0.0]
    for i in range(len(waypoints) - 1):
        cum_m.append(
            cum_m[-1]
            + haversine_km(
                waypoints[i][0],
                waypoints[i][1],
                waypoints[i + 1][0],
                waypoints[i + 1][1],
            )
            * 1000.0
        )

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

    stop_dist_m: dict[uuid.UUID, float] = {}
    for ts in trip_stops:
        st = stop_map.get(ts.stop_id)
        if st is None or not waypoints:
            stop_dist_m[ts.stop_id] = 0.0
            continue
        best_i = min(
            range(len(waypoints)),
            key=lambda i: haversine_km(
                st.latitude, st.longitude, waypoints[i][0], waypoints[i][1]
            ),
        )
        stop_dist_m[ts.stop_id] = cum_m[best_i]

    return waypoints, cum_m, stop_map, stop_dist_m


def reconcile_trip_stops_from_gps_history(
    db: Session,
    *,
    trip: Trip,
    now: datetime | None = None,
) -> tuple[list[TripEvent], list[TripEvent], TripEvent | None, bool]:
    """Reconcile all TripStop lifecycles using chronological ACCEPTED GPS history.

    Returns:
        (arrival_events, passed_events, completion_event, changed)
    """
    from app.services.event_service import (
        _create_event_with_outbox,
        invalidate_eta_cache,
        invalidate_trip_gps_cache,
    )
    from app.services.trip_service import transition_trip_status

    ts_now = now or datetime.now(timezone.utc)
    if ts_now.tzinfo is None:
        ts_now = ts_now.replace(tzinfo=timezone.utc)

    trip_stops = db.scalars(
        select(TripStop)
        .where(TripStop.trip_id == trip.id)
        .order_by(TripStop.stop_sequence.asc())
    ).all()
    if not trip_stops:
        return [], [], None, False

    accepted_recs = db.scalars(
        select(GpsRecord)
        .where(
            GpsRecord.trip_id == trip.id,
            GpsRecord.validation_status == GpsValidationStatus.ACCEPTED,
        )
        .order_by(GpsRecord.recorded_at.asc(), GpsRecord.sequence_number.asc())
    ).all()
    if not accepted_recs:
        return [], [], None, False

    waypoints, cum_m, stop_map, stop_dist_m = _route_geometry_and_stop_distances(
        db, trip
    )
    if not waypoints:
        return [], [], None, False

    # Pre-project accepted observations onto directional route geometry
    obs_progress: list[tuple[GpsRecord, float, datetime]] = []
    for rec in accepted_recs:
        rec_ts = rec.recorded_at
        if rec_ts.tzinfo is None:
            rec_ts = rec_ts.replace(tzinfo=timezone.utc)
        _, prog_m, _ = project_gps_onto_route(
            rec.latitude, rec.longitude, waypoints, cum_m
        )
        obs_progress.append((rec, prog_m, rec_ts))

    arrival_events: list[TripEvent] = []
    passed_events: list[TripEvent] = []
    completion_event: TripEvent | None = None
    changed = False

    schedule = db.scalar(
        select(Schedule).where(Schedule.id == trip.schedule_id)
    )
    is_morning = schedule is not None and schedule.shift == ShiftType.MORNING

    # 1. Check historical verified arrival for each unresolved stop in order
    for idx, ts in enumerate(trip_stops):
        if ts.lifecycle_status == "ARRIVED_CONFIRMED" or ts.actual_arrival_at is not None:
            if ts.lifecycle_status != "ARRIVED_CONFIRMED":
                ts.lifecycle_status = "ARRIVED_CONFIRMED"
                changed = True
            continue

        stop = stop_map.get(ts.stop_id)
        if stop is None:
            continue
        target_d_m = stop_dist_m.get(ts.stop_id, 0.0)

        # Require 2 consecutive chronological ACCEPTED observations within 50m & <= 5 km/h
        for j in range(1, len(obs_progress)):
            r_prev, p_prev, _ = obs_progress[j - 1]
            r_curr, p_curr, t_curr = obs_progress[j]

            d_prev = (
                haversine_km(r_prev.latitude, r_prev.longitude, stop.latitude, stop.longitude)
                * 1000.0
            )
            d_curr = (
                haversine_km(r_curr.latitude, r_curr.longitude, stop.latitude, stop.longitude)
                * 1000.0
            )
            if (
                d_prev <= settings.GPS_ARRIVAL_GEOFENCE_METERS
                and d_curr <= settings.GPS_ARRIVAL_GEOFENCE_METERS
                and r_prev.speed_kmh <= settings.GPS_ARRIVAL_MAX_SPEED_KMH
                and r_curr.speed_kmh <= settings.GPS_ARRIVAL_MAX_SPEED_KMH
                and abs(p_curr - target_d_m) <= INTERSECTION_PROGRESS_TOLERANCE_M
            ):
                # Enforce valid sequence: prior stops must already be resolved or passed
                prior_unresolved = any(
                    prev_ts.lifecycle_status in ("UPCOMING", "APPROACHING")
                    for prev_ts in trip_stops[:idx]
                )
                if prior_unresolved and p_curr < target_d_m - INTERSECTION_PROGRESS_TOLERANCE_M:
                    continue

                from_outage = (ts_now - t_curr).total_seconds() > OUTAGE_RECONCILE_AGE_SEC
                ts.actual_arrival_at = t_curr
                ts.lifecycle_status = "ARRIVED_CONFIRMED"
                ts.reconciled_from_gps_outage = ts.reconciled_from_gps_outage or from_outage
                changed = True

                is_final_stop = idx == len(trip_stops) - 1
                if not (is_morning and is_final_stop and stop.is_school_stop):
                    ev = _create_event_with_outbox(
                        db,
                        logical_event_id=f"{trip.id}-{stop.id}-ARRIVAL",
                        school_id=trip.school_id,
                        trip_id=trip.id,
                        stop_id=stop.id,
                        event_type="ARRIVAL",
                        event_timestamp=t_curr,
                        payload={
                            "stop_name": stop.name,
                            "stop_sequence": ts.stop_sequence,
                            "actual_arrival_at": t_curr.isoformat(),
                            "reconciled_from_gps_outage": ts.reconciled_from_gps_outage,
                        },
                    )
                    if ev is not None:
                        arrival_events.append(ev)
                break

    # 2. Evaluate latest sustained verified progress for PASSED_UNCONFIRMED / APPROACHING
    latest_rec, latest_prog_m, latest_ts = obs_progress[-1]
    prev_prog_m = obs_progress[-2][1] if len(obs_progress) >= 2 else latest_prog_m
    latest_from_outage = (ts_now - latest_ts).total_seconds() > OUTAGE_RECONCILE_AGE_SEC

    for ts in trip_stops:
        if ts.lifecycle_status == "ARRIVED_CONFIRMED":
            continue

        stop = stop_map.get(ts.stop_id)
        if stop is None:
            continue
        target_d_m = stop_dist_m.get(ts.stop_id, 0.0)

        sustained_pass = (
            latest_prog_m > target_d_m + PASS_TOLERANCE_M
            and prev_prog_m > target_d_m - 50.0
        ) or (latest_prog_m > target_d_m + LARGE_JUMP_PASS_TOLERANCE_M)

        if sustained_pass:
            if ts.lifecycle_status != "PASSED_UNCONFIRMED":
                ts.lifecycle_status = "PASSED_UNCONFIRMED"
                ts.passed_at = ts.passed_at or latest_ts
                ts.reconciled_from_gps_outage = (
                    ts.reconciled_from_gps_outage or latest_from_outage
                )
                changed = True

                ev_p = _create_event_with_outbox(
                    db,
                    logical_event_id=f"{trip.id}-{stop.id}-PASSED_UNCONFIRMED",
                    school_id=trip.school_id,
                    trip_id=trip.id,
                    stop_id=stop.id,
                    event_type="STOP_PASSED_UNCONFIRMED",
                    event_timestamp=latest_ts,
                    payload={
                        "stop_name": stop.name,
                        "stop_sequence": ts.stop_sequence,
                        "reconciled_from_gps_outage": ts.reconciled_from_gps_outage,
                    },
                )
                if ev_p is not None:
                    passed_events.append(ev_p)
        elif ts.lifecycle_status == "UPCOMING":
            # Never regress PASSED_UNCONFIRMED back to UPCOMING/APPROACHING
            rem_m = target_d_m - latest_prog_m
            if 0.0 < rem_m <= APPROACHING_DISTANCE_M:
                ts.lifecycle_status = "APPROACHING"
                changed = True

    # 3. Final destination completion ONLY when final stop is ARRIVED_CONFIRMED
    final_ts = trip_stops[-1]
    if (
        final_ts.lifecycle_status == "ARRIVED_CONFIRMED"
        and trip.status == TripStatus.ACTIVE
    ):
        transition_trip_status(
            db,
            trip=trip,
            new_status=TripStatus.COMPLETED,
            actor_user_id=None,
            request_id=f"verified-complete-{trip.id}",
        )
        final_stop = stop_map.get(final_ts.stop_id)
        final_ts_at = final_ts.actual_arrival_at or ts_now
        if is_morning:
            completion_event = _create_event_with_outbox(
                db,
                logical_event_id=f"{trip.id}-SCHOOL_ARRIVAL",
                school_id=trip.school_id,
                trip_id=trip.id,
                stop_id=final_ts.stop_id,
                event_type="SCHOOL_ARRIVAL",
                event_timestamp=final_ts_at,
                payload={
                    "stop_id": str(final_ts.stop_id),
                    "stop_name": final_stop.name if final_stop else "School",
                    "actual_arrival_at": final_ts_at.isoformat(),
                },
            )
        else:
            completion_event = _create_event_with_outbox(
                db,
                logical_event_id=f"{trip.id}-COMPLETION",
                school_id=trip.school_id,
                trip_id=trip.id,
                stop_id=final_ts.stop_id,
                event_type="COMPLETION",
                event_timestamp=final_ts_at,
                payload={
                    "stop_id": str(final_ts.stop_id),
                    "destination_stop": final_stop.name if final_stop else "Final Stop",
                    "completed_at": final_ts_at.isoformat(),
                },
            )
        invalidate_eta_cache(trip.id)
        invalidate_trip_gps_cache(trip.id)
        changed = True

    if changed or arrival_events or passed_events or completion_event is not None:
        db.commit()

    return arrival_events, passed_events, completion_event, changed
