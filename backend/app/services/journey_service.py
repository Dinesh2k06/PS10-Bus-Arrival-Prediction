"""Intelligent Journey Engine: route projection, landmarks, progress, and linear points."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

import numpy as np
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.ml.baseline import lookup_segment_stats
from app.ml.feature_contract import project_gps_onto_route, time_of_day_bucket
from app.ml.runtime_service import runtime_ml_service
from app.models import (
    GpsRecord,
    GpsValidationStatus,
    Route,
    RouteLandmark,
    Schedule,
    ShiftType,
    Stop,
    Trip,
    TripStop,
)
from app.schemas.eta import StopEtaPrediction
from app.schemas.journey import (
    JourneyPointOut,
    JourneySummaryOut,
    PointStatus,
    SmartJourneyResponse,
)
from app.services.assistant_service import IST, build_journey_assistant
from app.services.eta_service import compute_and_store_trip_etas, get_cached_trip_etas
from app.services.geo import (
    GpsFreshness,
    compute_freshness,
    get_directional_geometry_points,
    haversine_km,
)

BACKWARD_JUMP_TOLERANCE_M = 300.0


def _directional_geometry(
    schedule: Schedule,
) -> tuple[list[tuple[float, float]], list[float]]:
    geom_pts = get_directional_geometry_points(
        schedule.route.geometry_points, schedule.shift
    )
    waypoints = [(g.latitude, g.longitude) for g in geom_pts]
    cum_m = [0.0]
    for i in range(len(waypoints) - 1):
        d_m = (
            haversine_km(
                waypoints[i][0],
                waypoints[i][1],
                waypoints[i + 1][0],
                waypoints[i + 1][1],
            )
            * 1000.0
        )
        cum_m.append(cum_m[-1] + d_m)
    return waypoints, cum_m


def _match_stop_distance_m(
    stop: Stop | None,
    waypoints: list[tuple[float, float]],
    cum_m: list[float],
    fallback_idx: int,
) -> float:
    if stop is None or not waypoints:
        idx = min(max(0, fallback_idx), max(0, len(cum_m) - 1))
        return cum_m[idx] if cum_m else 0.0
    best_idx = 0
    best_dist = float("inf")
    for idx, (lat, lon) in enumerate(waypoints):
        d = haversine_km(stop.latitude, stop.longitude, lat, lon)
        if d < best_dist:
            best_dist = d
            best_idx = idx
    return cum_m[best_idx]


def build_smart_journey(
    db: Session,
    *,
    trip: Trip,
    assigned_stop_id: uuid.UUID | None,
    now: datetime | None = None,
) -> SmartJourneyResponse:
    """Compute authoritative Smart Journey state from verified GPS, events, and ETAs."""
    ts_now = now or datetime.now(timezone.utc)
    if ts_now.tzinfo is None:
        ts_now = ts_now.replace(tzinfo=timezone.utc)

    schedule = db.scalar(
        select(Schedule)
        .where(Schedule.id == trip.schedule_id)
        .options(
            joinedload(Schedule.bus),
            joinedload(Schedule.route).joinedload(Route.geometry_points),
        )
    )
    if schedule is None or not schedule.route.geometry_points:
        raise ValueError("Trip schedule or route geometry missing")

    waypoints, cum_m = _directional_geometry(schedule)
    total_dist_m = max(1.0, cum_m[-1]) if cum_m else 1.0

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

    # Accepted GPS observations ordered newest-first (for latest, recent speeds, and continuity)
    accepted_gps = db.scalars(
        select(GpsRecord)
        .where(
            GpsRecord.trip_id == trip.id,
            GpsRecord.validation_status == GpsValidationStatus.ACCEPTED,
        )
        .order_by(GpsRecord.recorded_at.desc(), GpsRecord.sequence_number.desc())
        .limit(5)
    ).all()

    latest_gps = accepted_gps[0] if accepted_gps else None
    obs_ts = latest_gps.recorded_at if latest_gps else None
    if obs_ts is not None and obs_ts.tzinfo is None:
        obs_ts = obs_ts.replace(tzinfo=timezone.utc)

    freshness, _ = compute_freshness(obs_ts, ts_now)

    # Project latest verified GPS with continuity check against previous accepted point
    cur_seg = 0
    progress_m = 0.0
    if latest_gps is not None:
        cur_seg, progress_m, _ = project_gps_onto_route(
            latest_gps.latitude, latest_gps.longitude, waypoints, cum_m
        )
        if len(accepted_gps) > 1:
            _, prev_progress_m, _ = project_gps_onto_route(
                accepted_gps[1].latitude,
                accepted_gps[1].longitude,
                waypoints,
                cum_m,
            )
            if prev_progress_m - progress_m > BACKWARD_JUMP_TOLERANCE_M:
                progress_m = prev_progress_m

    progress_pct = round(min(100.0, max(0.0, (progress_m / total_dist_m) * 100.0)), 1)

    # Load ETAs from cache or compute without extra DB writes
    cached_etas = get_cached_trip_etas(trip.id)
    if cached_etas is not None:
        etas = [StopEtaPrediction(**c) for c in cached_etas]
    else:
        etas = compute_and_store_trip_etas(db, trip=trip, now=ts_now, persist_rows=False)
    eta_by_stop = {e.stop_id: e for e in etas}

    # Origin & Destination labels
    if schedule.shift == ShiftType.MORNING:
        journey_type = "MORNING_PICKUP"
        origin_name = "Coimbatore Central Bus Depot (Synthetic Origin)"
        dest_name = "Coimbatore Synthetic Academy Campus"
    else:
        journey_type = "EVENING_DROPOFF"
        origin_name = "Coimbatore Synthetic Academy Campus"
        dest_name = (
            stop_map[trip_stops[-1].stop_id].name
            if trip_stops and trip_stops[-1].stop_id in stop_map
            else "Route Terminal"
        )

    # Build ordered route points: ORIGIN -> PASSENGER_STOPs + LANDMARKs -> DESTINATION
    points: list[JourneyPointOut] = [
        JourneyPointOut(
            point_id=f"origin-{trip.id}",
            point_type="ORIGIN",
            display_name=origin_name,
            distance_along_route_m=0.0,
            scheduled_arrival=trip.effective_departure_at or trip.started_at,
            actual_arrival=trip.started_at,
            status="PASSED" if trip.started_at else "UPCOMING",
        )
    ]

    last_verified_stop: str | None = None
    next_stop: str | None = None
    assigned_dist_m: float | None = None
    stops_before_assigned: int | None = None
    near_verified_stop = False

    for idx, ts in enumerate(trip_stops):
        stop = stop_map.get(ts.stop_id)
        if stop is not None and stop.is_school_stop and schedule.shift == ShiftType.MORNING:
            # Morning school arrival is represented by the DESTINATION point below
            continue
        stop_name = stop.name if stop else f"Stop {ts.stop_sequence}"
        dist_m = _match_stop_distance_m(stop, waypoints, cum_m, idx)
        eta = eta_by_stop.get(ts.stop_id)

        if ts.actual_arrival_at is not None or ts.lifecycle_status == "ARRIVED_CONFIRMED":
            p_status: PointStatus = "ARRIVED"
            last_verified_stop = stop_name
            if (
                latest_gps is not None
                and stop is not None
                and haversine_km(
                    latest_gps.latitude, latest_gps.longitude, stop.latitude, stop.longitude
                )
                * 1000.0
                <= 75.0
            ):
                near_verified_stop = True
        elif ts.lifecycle_status == "PASSED_UNCONFIRMED":
            p_status = "PASSED"
        else:
            p_status = "UPCOMING"
            if next_stop is None:
                next_stop = stop_name

        if assigned_stop_id is not None and ts.stop_id == assigned_stop_id:
            assigned_dist_m = dist_m
            stops_before_assigned = sum(
                1
                for prior in trip_stops[:idx]
                if prior.actual_arrival_at is None
                and prior.lifecycle_status not in ("ARRIVED_CONFIRMED", "PASSED_UNCONFIRMED")
            )

        points.append(
            JourneyPointOut(
                point_id=str(ts.stop_id),
                point_type="PASSENGER_STOP",
                display_name=stop_name,
                distance_along_route_m=round(dist_m, 1),
                scheduled_arrival=ts.scheduled_arrival_at,
                predicted_arrival=eta.predicted_arrival if eta else None,
                actual_arrival=ts.actual_arrival_at,
                status=p_status,
                is_assigned_stop=(assigned_stop_id == ts.stop_id),
            )
        )

    # Landmarks (separate from passenger stops, no dwell, no ML target)
    landmarks = db.scalars(
        select(RouteLandmark)
        .where(
            RouteLandmark.route_id == schedule.route_id,
            RouteLandmark.is_active.is_(True),
            RouteLandmark.direction.in_(["BOTH", schedule.shift.value]),
        )
        .order_by(RouteLandmark.display_order.asc())
    ).all()

    last_passed_lm: str | None = None
    next_lm: str | None = None
    for lm in landmarks:
        _, lm_dist, _ = project_gps_onto_route(
            lm.latitude, lm.longitude, waypoints, cum_m
        )
        if latest_gps is None:
            lm_status: PointStatus = "UNKNOWN"
        elif progress_m >= lm_dist:
            lm_status = "PASSED"
            last_passed_lm = lm.name
        else:
            lm_status = "UPCOMING"
            if next_lm is None:
                next_lm = lm.name

        points.append(
            JourneyPointOut(
                point_id=f"lm-{lm.id}",
                point_type="LANDMARK",
                display_name=lm.name,
                distance_along_route_m=round(lm_dist, 1),
                status=lm_status,
            )
        )

    school_trip_stop = (
        next(
            (
                ts
                for ts in trip_stops
                if ts.stop_id in stop_map and stop_map[ts.stop_id].is_school_stop
            ),
            None,
        )
        if schedule.shift == ShiftType.MORNING
        else None
    )
    points.append(
        JourneyPointOut(
            point_id=f"dest-{trip.id}",
            point_type="DESTINATION",
            display_name=dest_name,
            distance_along_route_m=round(total_dist_m, 1),
            scheduled_arrival=school_trip_stop.scheduled_arrival_at
            if school_trip_stop
            else None,
            predicted_arrival=(
                eta_by_stop[school_trip_stop.stop_id].predicted_arrival
                if school_trip_stop and school_trip_stop.stop_id in eta_by_stop
                else None
            ),
            actual_arrival=(
                school_trip_stop.actual_arrival_at
                if school_trip_stop and school_trip_stop.actual_arrival_at
                else trip.completed_at
            ),
            status="ARRIVED"
            if (
                trip.status.value == "COMPLETED"
                or (school_trip_stop and school_trip_stop.actual_arrival_at is not None)
            )
            else "UPCOMING",
        )
    )

    # Sort intermediate points by distance_along_route_m (origin first, destination last)
    origin_pt = points[0]
    dest_pt = points[-1]
    middle_pts = sorted(points[1:-1], key=lambda p: p.distance_along_route_m)
    ordered_points = [origin_pt, *middle_pts, dest_pt]

    rem_dist_m = (
        max(0.0, round(assigned_dist_m - progress_m, 1))
        if assigned_dist_m is not None
        else None
    )
    recent_speeds = [float(r.speed_kmh) for r in accepted_gps]
    recent_avg_speed = round(float(np.mean(recent_speeds)), 2) if recent_speeds else None

    # Historical segment speed for assistant slow-speed check
    hist_seg_speed: float | None = None
    if runtime_ml_service.segment_stats and obs_ts is not None:
        tod = time_of_day_bucket(obs_ts.astimezone(IST).hour)
        hist_seg_speed, _ = lookup_segment_stats(
            runtime_ml_service.segment_stats,
            route_code=schedule.route.route_code,
            direction=schedule.shift.value,
            segment_idx=cur_seg,
            tod_bucket=tod,
        )

    assigned_eta = eta_by_stop.get(assigned_stop_id) if assigned_stop_id else None
    rev = f"{obs_ts.isoformat() if obs_ts else 'none'}|{freshness.value}|{trip.status.value}"

    summary = JourneySummaryOut(
        trip_id=trip.id,
        bus_id=trip.bus_id,
        bus_code=schedule.bus.bus_code,
        route_code=schedule.route.route_code,
        route_name=schedule.route.name,
        journey_type=journey_type,  # type: ignore[arg-type]
        simulation_mode=trip.simulation_mode,
        trip_status=trip.status.value,
        origin=origin_name,
        destination=dest_name,
        progress_percent=progress_pct,
        total_distance_m=round(total_dist_m, 1),
        distance_travelled_m=round(progress_m, 1),
        current_segment=cur_seg,
        current_speed_kmh=latest_gps.speed_kmh if latest_gps else None,
        recent_avg_speed_kmh=recent_avg_speed,
        last_verified_location=(
            {"latitude": latest_gps.latitude, "longitude": latest_gps.longitude}
            if latest_gps
            else None
        ),
        last_gps_timestamp=obs_ts,
        gps_freshness=freshness.value,
        assigned_stop_id=assigned_stop_id,
        remaining_distance_m=rem_dist_m,
        stops_before_assigned_stop=stops_before_assigned,
        next_stop=next_stop,
        last_verified_stop=last_verified_stop,
        last_passed_landmark=last_passed_lm,
        next_landmark=next_lm,
        prediction_revision=rev,
    )

    recent_with_ts = [
        (
            float(r.speed_kmh),
            r.recorded_at if r.recorded_at.tzinfo else r.recorded_at.replace(tzinfo=timezone.utc),
        )
        for r in accepted_gps
    ]
    assistant = build_journey_assistant(
        journey=summary,
        route_points=ordered_points,
        recent_speeds_with_ts=recent_with_ts,
        hist_segment_speed_kmh=hist_seg_speed,
        assigned_eta_predicted=assigned_eta.predicted_arrival if assigned_eta else None,
        assigned_eta_delay_min=assigned_eta.delay_minutes if assigned_eta else None,
        assigned_eta_delayed=bool(assigned_eta and assigned_eta.delay_flag),
        near_verified_stop=near_verified_stop,
        now=ts_now,
    )

    return SmartJourneyResponse(
        journey=summary,
        route_points=ordered_points,
        assistant=assistant,
        server_time=ts_now,
    )
