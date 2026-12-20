"""Service layer for E3 Intelligent Transportation Control Centre."""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload

from app.ml.runtime_service import runtime_ml_service
from app.models import (
    Bus,
    EtaPrediction,
    EventOutbox,
    Route,
    RouteLandmark,
    RouteStop,
    Schedule,
    ScheduleStop,
    ShiftType,
    Trip,
    TripEvent,
    TripStatus,
    TripStop,
)
from app.schemas.control_centre import (
    AdminBusDetailResponse,
    AdminRouteDetailOut,
    AdminScheduleDetailOut,
    AdminTripHistoryItem,
    FleetBusStateOut,
    FleetKpisOut,
    FleetOverviewResponse,
    FleetRecentEventOut,
    OfflineAnalyticsResponse,
    OutboxRetryResponse,
    RouteLandmarkOut,
    RouteStopDetailOut,
    RuntimeMonitoringResponse,
    ScheduleFeasibilityWarning,
)
from app.schemas.eta import StopEtaPrediction
from app.schemas.gps import LatestGpsSnapshot
from app.core.audit import record_access_log
from app.services.eta_service import get_cached_trip_etas
from app.services.geo import (
    GpsFreshness,
    compute_freshness,
    get_directional_geometry_points,
    haversine_km,
)
from app.services.gps_cache import get_latest_gps_with_fallback
from app.services.journey_service import build_smart_journey

DELAY_THRESHOLD_MINUTES = 5.0
RUNTIME_MIN_SAMPLES = 5
EXPECTED_SIM_SPEED_KMH = 35.0


def _parse_dt(val: str | datetime | None) -> datetime | None:
    if val is None or isinstance(val, datetime):
        return val
    return datetime.fromisoformat(val.replace("Z", "+00:00"))


def _build_latest_snapshot(raw: dict[str, Any] | None) -> LatestGpsSnapshot | None:
    if raw is None:
        return None
    rec_dt = _parse_dt(raw["recorded_at"])
    rcv_dt = _parse_dt(raw["received_at"])
    assert rec_dt is not None and rcv_dt is not None
    freshness, age_sec = compute_freshness(rec_dt)
    return LatestGpsSnapshot(
        bus_id=uuid.UUID(raw["bus_id"]),
        trip_id=uuid.UUID(raw["trip_id"]),
        latitude=float(raw["latitude"]),
        longitude=float(raw["longitude"]),
        speed_kmh=float(raw["speed_kmh"]),
        recorded_at=rec_dt,
        received_at=rcv_dt,
        sequence_number=int(raw["sequence_number"]),
        freshness=freshness,
        age_seconds=age_sec,
    )


def _compute_bus_states(
    db: Session, school_id: uuid.UUID
) -> tuple[list[FleetBusStateOut], dict[uuid.UUID, Trip]]:
    buses = db.scalars(
        select(Bus).where(Bus.school_id == school_id).order_by(Bus.bus_code)
    ).all()
    active_trips = db.scalars(
        select(Trip).where(
            Trip.school_id == school_id, Trip.status == TripStatus.ACTIVE
        )
    ).all()
    trip_by_bus = {t.bus_id: t for t in active_trips}
    schedules = (
        db.scalars(
            select(Schedule)
            .where(Schedule.school_id == school_id)
            .options(joinedload(Schedule.route))
        )
        .unique()
        .all()
    )
    sched_by_id = {s.id: s for s in schedules}

    bus_states: list[FleetBusStateOut] = []
    for bus in buses:
        trip = trip_by_bus.get(bus.id)
        if trip is None:
            bus_states.append(
                FleetBusStateOut(
                    bus_id=bus.id,
                    bus_code=bus.bus_code,
                    registration_no=bus.registration_no,
                    capacity=bus.capacity,
                    is_active=bus.is_active,
                    gps_freshness=GpsFreshness.UNAVAILABLE.value,
                )
            )
            continue

        raw_gps = get_latest_gps_with_fallback(trip.id, db)
        snap = _build_latest_snapshot(raw_gps)
        freshness = snap.freshness.value if snap else GpsFreshness.UNAVAILABLE.value
        cached_etas = get_cached_trip_etas(trip.id) or []

        upcoming = [e for e in cached_etas if not e.get("arrived")]
        next_eta = upcoming[0] if upcoming else None
        max_delay = max(
            (
                float(e["delay_minutes"])
                for e in upcoming
                if e.get("delay_minutes") is not None
            ),
            default=None,
        )
        is_delayed = any(
            bool(e.get("delay_flag"))
            or (
                e.get("delay_minutes") is not None
                and float(e["delay_minutes"]) > DELAY_THRESHOLD_MINUTES
            )
            for e in upcoming
        )
        pred_arr_raw = next_eta.get("predicted_arrival") if next_eta else None
        pred_arr = _parse_dt(pred_arr_raw)

        sched = sched_by_id.get(trip.schedule_id)
        bus_states.append(
            FleetBusStateOut(
                bus_id=bus.id,
                bus_code=bus.bus_code,
                registration_no=bus.registration_no,
                capacity=bus.capacity,
                is_active=bus.is_active,
                trip_id=trip.id,
                trip_status=trip.status,
                simulation_mode=trip.simulation_mode,
                schedule_code=sched.schedule_code if sched else None,
                route_id=sched.route_id if sched else None,
                route_code=sched.route.route_code if sched and sched.route else None,
                route_name=sched.route.name if sched and sched.route else None,
                direction=sched.shift if sched else None,
                latest_gps=snap,
                gps_freshness=freshness,
                speed_kmh=snap.speed_kmh if snap else None,
                is_delayed=is_delayed,
                delay_minutes=round(max_delay, 2) if max_delay is not None else None,
                next_stop_name=next_eta.get("stop_name") if next_eta else None,
                predicted_arrival=pred_arr,
            )
        )
    return bus_states, trip_by_bus


def get_fleet_overview(db: Session, school_id: uuid.UUID) -> FleetOverviewResponse:
    now = datetime.now(timezone.utc)
    bus_states, _ = _compute_bus_states(db, school_id)

    total_buses = len(bus_states)
    active_trips = sum(1 for b in bus_states if b.trip_id is not None)
    inactive_buses = total_buses - active_trips
    delayed_buses = sum(1 for b in bus_states if b.trip_id is not None and b.is_delayed)
    live_gps = sum(
        1
        for b in bus_states
        if b.trip_id is not None and b.gps_freshness == GpsFreshness.LIVE.value
    )
    stale_gps = sum(
        1
        for b in bus_states
        if b.trip_id is not None
        and b.gps_freshness
        in {GpsFreshness.STALE.value, GpsFreshness.EXTENDED_OUTAGE.value}
    )
    unavailable_gps = sum(
        1
        for b in bus_states
        if b.trip_id is not None and b.gps_freshness == GpsFreshness.UNAVAILABLE.value
    )

    completed_trips = int(
        db.scalar(
            select(func.count(Trip.id)).where(
                Trip.school_id == school_id,
                Trip.status == TripStatus.COMPLETED,
            )
        )
        or 0
    )

    recent_events_rows = db.scalars(
        select(TripEvent)
        .where(TripEvent.school_id == school_id)
        .order_by(TripEvent.created_at.desc())
        .limit(20)
    ).all()

    trip_bus_map: dict[uuid.UUID, str] = {}
    if recent_events_rows:
        bus_code_by_id = {b.bus_id: b.bus_code for b in bus_states}
        trip_ids = {ev.trip_id for ev in recent_events_rows}
        trips_rows = db.scalars(select(Trip).where(Trip.id.in_(trip_ids))).all()
        trip_bus_map = {
            t.id: bus_code_by_id[t.bus_id]
            for t in trips_rows
            if t.bus_id in bus_code_by_id
        }

    recent_events = [
        FleetRecentEventOut(
            id=ev.id,
            logical_event_id=ev.logical_event_id,
            trip_id=ev.trip_id,
            bus_code=trip_bus_map.get(ev.trip_id),
            stop_id=ev.stop_id,
            event_type=ev.event_type,
            event_timestamp=ev.event_timestamp,
            payload=ev.payload or {},
        )
        for ev in recent_events_rows
    ]

    return FleetOverviewResponse(
        server_time=now,
        kpis=FleetKpisOut(
            total_buses=total_buses,
            active_trips=active_trips,
            inactive_buses=inactive_buses,
            delayed_buses=delayed_buses,
            live_gps_buses=live_gps,
            stale_gps_buses=stale_gps,
            unavailable_gps_buses=unavailable_gps,
            completed_trips=completed_trips,
            recent_events_count=len(recent_events),
        ),
        buses=bus_states,
        recent_events=recent_events,
    )


def get_admin_bus_detail(
    db: Session, school_id: uuid.UUID, bus_id: uuid.UUID
) -> AdminBusDetailResponse:
    now = datetime.now(timezone.utc)
    bus_states, trip_by_bus = _compute_bus_states(db, school_id)
    bus_state = next((b for b in bus_states if b.bus_id == bus_id), None)
    if bus_state is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Bus not found"
        )

    trip = trip_by_bus.get(bus_id)
    journey = None
    etas: list[StopEtaPrediction] = []
    if trip is not None:
        journey = build_smart_journey(db, trip=trip, assigned_stop_id=None, now=now)
        cached_etas = get_cached_trip_etas(trip.id) or []
        etas = [StopEtaPrediction(**item) for item in cached_etas]

    return AdminBusDetailResponse(
        server_time=now,
        bus_state=bus_state,
        journey=journey,
        etas=etas,
    )


def list_admin_trips(
    db: Session,
    school_id: uuid.UUID,
    status_filter: TripStatus | None = None,
    limit: int = 50,
    offset: int = 0,
) -> list[AdminTripHistoryItem]:
    stmt = (
        select(Trip)
        .where(Trip.school_id == school_id)
        .order_by(Trip.created_at.desc())
        .offset(offset)
        .limit(limit)
    )
    if status_filter is not None:
        stmt = stmt.where(Trip.status == status_filter)

    trips = db.scalars(stmt).all()
    bus_map = {
        b.id: b
        for b in db.scalars(select(Bus).where(Bus.school_id == school_id)).all()
    }
    route_map = {
        r.id: r
        for r in db.scalars(select(Route).where(Route.school_id == school_id)).all()
    }
    sched_map = {
        s.id: s
        for s in db.scalars(
            select(Schedule).where(Schedule.school_id == school_id)
        ).all()
    }
    return [
        AdminTripHistoryItem(
            id=t.id,
            bus_id=t.bus_id,
            bus_code=bus_map[t.bus_id].bus_code if t.bus_id in bus_map else "—",
            route_code=(
                route_map[sched_map[t.schedule_id].route_id].route_code
                if t.schedule_id in sched_map
                and sched_map[t.schedule_id].route_id in route_map
                else "—"
            ),
            route_name=(
                route_map[sched_map[t.schedule_id].route_id].name
                if t.schedule_id in sched_map
                and sched_map[t.schedule_id].route_id in route_map
                else "—"
            ),
            schedule_id=t.schedule_id,
            schedule_code=sched_map[t.schedule_id].schedule_code if t.schedule_id in sched_map else "—",
            shift=sched_map[t.schedule_id].shift if t.schedule_id in sched_map else ShiftType.MORNING,
            operating_date=t.operating_date,
            status=t.status,
            simulation_mode=t.simulation_mode,
            actual_departure_at=t.actual_departure_at,
            completed_at=t.completed_at,
            created_at=t.created_at,
        )
        for t in trips
    ]


def _route_geometry_total_km(route: Route) -> float:
    pts = get_directional_geometry_points(route.geometry_points, ShiftType.MORNING)
    if len(pts) < 2:
        return 0.0
    total = 0.0
    for i in range(len(pts) - 1):
        total += haversine_km(
            pts[i].latitude, pts[i].longitude, pts[i + 1].latitude, pts[i + 1].longitude
        )
    return round(total, 2)


def list_admin_routes_detail(
    db: Session, school_id: uuid.UUID
) -> list[AdminRouteDetailOut]:
    routes = (
        db.scalars(
            select(Route)
            .where(Route.school_id == school_id)
            .options(
                joinedload(Route.route_stops).joinedload(RouteStop.stop),
                joinedload(Route.geometry_points),
            )
            .order_by(Route.route_code)
        )
        .unique()
        .all()
    )
    all_landmarks = db.scalars(
        select(RouteLandmark).where(
            RouteLandmark.school_id == school_id,
            RouteLandmark.is_active.is_(True),
        )
    ).all()
    landmarks_by_route: dict[uuid.UUID, list[RouteLandmark]] = {}
    for lm in all_landmarks:
        landmarks_by_route.setdefault(lm.route_id, []).append(lm)

    all_schedules = (
        db.scalars(
            select(Schedule)
            .where(Schedule.school_id == school_id)
            .options(joinedload(Schedule.bus))
        )
        .unique()
        .all()
    )
    bus_codes_by_route: dict[uuid.UUID, set[str]] = {}
    for sched in all_schedules:
        if sched.bus:
            bus_codes_by_route.setdefault(sched.route_id, set()).add(
                sched.bus.bus_code
            )

    result: list[AdminRouteDetailOut] = []
    for r in routes:
        ordered_stops = sorted(r.route_stops, key=lambda rs: rs.stop_sequence)
        stop_details = [
            RouteStopDetailOut(
                stop_id=rs.stop_id,
                stop_code=rs.stop.stop_code,
                name=rs.stop.name,
                stop_sequence=rs.stop_sequence,
                distance_from_start_km=float(rs.distance_from_start_km),
                latitude=float(rs.stop.latitude),
                longitude=float(rs.stop.longitude),
                is_school_stop=bool(rs.stop.is_school_stop),
            )
            for rs in ordered_stops
        ]
        landmarks = sorted(
            landmarks_by_route.get(r.id, []),
            key=lambda lm: (lm.direction, lm.display_order),
        )
        bus_codes = sorted(bus_codes_by_route.get(r.id, set()))
        first_stop = next(
            (rs for rs in ordered_stops if not rs.stop.is_school_stop), None
        )
        depot_to_stop1_km = (
            float(first_stop.distance_from_start_km) if first_stop else 0.0
        )
        total_km = _route_geometry_total_km(r)
        if total_km == 0.0 and ordered_stops:
            total_km = float(ordered_stops[-1].distance_from_start_km)

        result.append(
            AdminRouteDetailOut(
                id=r.id,
                route_code=r.route_code,
                name=r.name,
                direction=r.direction,
                is_active=r.is_active,
                assigned_bus_codes=bus_codes,
                morning_origin="Central Bus Depot (Synthetic)",
                morning_destination="Greenfield Synthetic Public School",
                evening_origin="Greenfield Synthetic Public School",
                evening_destination=(
                    ordered_stops[0].stop.name if ordered_stops else "Final Drop-off Stop"
                ),
                total_distance_km=total_km,
                depot_to_stop1_km=round(depot_to_stop1_km, 2),
                stops=stop_details,
                landmarks=[
                    RouteLandmarkOut(
                        id=lm.id,
                        name=lm.name,
                        landmark_type=lm.landmark_type,
                        direction=lm.direction,
                        latitude=float(lm.latitude),
                        longitude=float(lm.longitude),
                        distance_along_route_m=float(lm.distance_along_route_m),
                        display_order=lm.display_order,
                        is_active=lm.is_active,
                    )
                    for lm in landmarks
                ],
            )
        )
    return result


def list_admin_schedules_detail(
    db: Session, school_id: uuid.UUID
) -> list[AdminScheduleDetailOut]:
    schedules = (
        db.scalars(
            select(Schedule)
            .where(Schedule.school_id == school_id)
            .options(
                joinedload(Schedule.bus),
                joinedload(Schedule.route)
                .joinedload(Route.route_stops)
                .joinedload(RouteStop.stop),
                joinedload(Schedule.schedule_stops).joinedload(ScheduleStop.stop),
            )
            .order_by(Schedule.schedule_code)
        )
        .unique()
        .all()
    )

    out: list[AdminScheduleDetailOut] = []
    for sched in schedules:
        ordered_ss = sorted(sched.schedule_stops, key=lambda ss: ss.stop_sequence)
        dep_minutes = sched.departure_time.hour * 60 + sched.departure_time.minute
        total_duration_min: float | None = None
        if ordered_ss:
            last_arr = ordered_ss[-1].planned_arrival_time
            last_minutes = last_arr.hour * 60 + last_arr.minute
            if last_minutes >= dep_minutes:
                total_duration_min = float(last_minutes - dep_minutes)

        feasibility: ScheduleFeasibilityWarning | None = None
        if sched.shift == ShiftType.MORNING and ordered_ss:
            first_ss = ordered_ss[0]
            first_rs = next(
                (
                    rs
                    for rs in sched.route.route_stops
                    if rs.stop_id == first_ss.stop_id
                ),
                None,
            )
            if first_rs is not None:
                depot_km = float(first_rs.distance_from_start_km)
                arr_min = (
                    first_ss.planned_arrival_time.hour * 60
                    + first_ss.planned_arrival_time.minute
                )
                window_min = float(max(0, arr_min - dep_minutes))
                est_min = round((depot_km / EXPECTED_SIM_SPEED_KMH) * 60.0, 1)
                feasible = window_min >= est_min
                warning = None
                if not feasible:
                    warning = (
                        f"Depot-to-Stop-1 distance is {depot_km:.2f} km "
                        f"(~{est_min:.1f} min at {EXPECTED_SIM_SPEED_KMH:.0f} km/h), "
                        f"exceeding the {window_min:.0f}-min scheduled window."
                    )
                feasibility = ScheduleFeasibilityWarning(
                    route_code=sched.route.route_code,
                    depot_to_stop1_km=round(depot_km, 2),
                    scheduled_window_minutes=window_min,
                    estimated_minutes_at_35kmh=est_min,
                    feasible=feasible,
                    warning_message=warning,
                )

        out.append(
            AdminScheduleDetailOut(
                id=sched.id,
                schedule_code=sched.schedule_code,
                shift=sched.shift,
                departure_time=sched.departure_time,
                is_active=sched.is_active,
                bus_code=sched.bus.bus_code,
                route_code=sched.route.route_code,
                route_name=sched.route.name,
                total_duration_minutes=total_duration_min,
                feasibility=feasibility,
                stops=[
                    {
                        "stop_id": str(ss.stop_id),
                        "stop_sequence": ss.stop_sequence,
                        "stop_name": ss.stop.name,
                        "planned_arrival_time": ss.planned_arrival_time.strftime(
                            "%H:%M:%S"
                        ),
                    }
                    for ss in ordered_ss
                ],
            )
        )
    return out


def _read_json_if_exists(path: Path) -> dict[str, Any] | None:
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None


def get_offline_ai_analytics() -> OfflineAnalyticsResponse:
    repo_root = Path(__file__).resolve().parents[3]
    app_root = Path("/app")

    def _find(rel: str) -> dict[str, Any] | None:
        return _read_json_if_exists(app_root / rel) or _read_json_if_exists(
            repo_root / rel
        )

    v2_meta = _find("artifacts/models_v2/metadata.json")
    v2_eval = _find("reports/ml_v2/evaluation_report.json")
    v1_eval = _find("reports/ml_v1/evaluation_report.json") or _find(
        "reports/ml/evaluation_report.json"
    )
    if v2_meta is None:
        v2_meta = runtime_ml_service.metadata

    return OfflineAnalyticsResponse(
        active_model=v2_meta,
        v2_evaluation=v2_eval,
        v1_evaluation=v1_eval,
        source_note=(
            "Offline evaluation metrics are computed on synthetic held-out test trips "
            "and preserved from the trained V1 and V2 artifacts."
        ),
    )


def get_runtime_ai_monitoring(
    db: Session, school_id: uuid.UUID
) -> RuntimeMonitoringResponse:
    now = datetime.now(timezone.utc)
    total_preds = int(
        db.scalar(
            select(func.count(EtaPrediction.id)).where(
                EtaPrediction.school_id == school_id
            )
        )
        or 0
    )
    completed_stops = int(
        db.scalar(
            select(func.count(TripStop.id))
            .join(Trip, TripStop.trip_id == Trip.id)
            .where(
                Trip.school_id == school_id,
                TripStop.actual_arrival_at.is_not(None),
            )
        )
        or 0
    )

    method_rows = db.execute(
        select(EtaPrediction.prediction_method, func.count(EtaPrediction.id))
        .where(EtaPrediction.school_id == school_id)
        .group_by(EtaPrediction.prediction_method)
    ).all()
    freshness_rows = db.execute(
        select(EtaPrediction.gps_freshness, func.count(EtaPrediction.id))
        .where(EtaPrediction.school_id == school_id)
        .group_by(EtaPrediction.gps_freshness)
    ).all()

    # Select at most one prediction per (trip_id, target_stop_id):
    # the latest prediction made at least 60s before actual_arrival_at.
    completed_trip_stops = db.execute(
        select(TripStop.trip_id, TripStop.stop_id, TripStop.actual_arrival_at)
        .join(Trip, TripStop.trip_id == Trip.id)
        .where(
            Trip.school_id == school_id,
            TripStop.actual_arrival_at.is_not(None),
        )
        .order_by(TripStop.actual_arrival_at.desc())
        .limit(200)
    ).all()

    abs_errors_min: list[float] = []
    signed_errors_min: list[float] = []
    recent_comparisons: list[dict[str, Any]] = []

    for trip_id, stop_id, actual_at in completed_trip_stops:
        if actual_at is None:
            continue
        pred = db.scalar(
            select(EtaPrediction)
            .where(
                EtaPrediction.school_id == school_id,
                EtaPrediction.trip_id == trip_id,
                EtaPrediction.target_stop_id == stop_id,
                EtaPrediction.predicted_arrival.is_not(None),
                EtaPrediction.prediction_timestamp <= actual_at,
            )
            .order_by(EtaPrediction.prediction_timestamp.desc())
            .limit(1)
        )
        if pred is None or pred.predicted_arrival is None:
            continue
        horizon_sec = (actual_at - pred.prediction_timestamp).total_seconds()
        if horizon_sec < 60.0:
            continue
        err_min = (pred.predicted_arrival - actual_at).total_seconds() / 60.0
        abs_errors_min.append(abs(err_min))
        signed_errors_min.append(err_min)
        if len(recent_comparisons) < 15:
            recent_comparisons.append(
                {
                    "trip_id": str(trip_id),
                    "stop_id": str(stop_id),
                    "prediction_method": pred.prediction_method,
                    "predicted_arrival": pred.predicted_arrival.isoformat(),
                    "actual_arrival": actual_at.isoformat(),
                    "error_minutes": round(err_min, 2),
                }
            )

    evaluated_pairs = len(abs_errors_min)
    sufficient = evaluated_pairs >= RUNTIME_MIN_SAMPLES
    runtime_mae = (
        round(sum(abs_errors_min) / evaluated_pairs, 3) if sufficient else None
    )
    runtime_bias = (
        round(sum(signed_errors_min) / evaluated_pairs, 3) if sufficient else None
    )

    return RuntimeMonitoringResponse(
        server_time=now,
        total_eta_predictions=total_preds,
        completed_trip_stops=completed_stops,
        evaluated_pairs=evaluated_pairs,
        minimum_sample_threshold=RUNTIME_MIN_SAMPLES,
        sufficient_data=sufficient,
        runtime_mae_minutes=runtime_mae,
        runtime_bias_minutes=runtime_bias,
        method_distribution={str(k): int(v) for k, v in method_rows},
        freshness_distribution={str(k): int(v) for k, v in freshness_rows},
        active_model_version=runtime_ml_service.model_version,
        recent_comparisons=recent_comparisons,
    )


def retry_outbox_entry(
    db: Session,
    *,
    school_id: uuid.UUID,
    outbox_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    request_id: str,
) -> OutboxRetryResponse:
    row = db.scalar(
        select(EventOutbox).where(
            EventOutbox.id == outbox_id,
            EventOutbox.school_id == school_id,
        )
    )
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Outbox entry not found"
        )
    if row.delivery_status == "SENT":
        return OutboxRetryResponse(
            id=row.id,
            event_id=row.event_id,
            delivery_status=row.delivery_status,
            attempt_count=row.attempt_count,
            next_attempt_at=row.next_attempt_at,
            message="Outbox entry is already delivered (SENT); no retry needed.",
        )

    now = datetime.now(timezone.utc)
    row.delivery_status = "PENDING"
    row.next_attempt_at = now
    row.last_error = None
    record_access_log(
        db,
        school_id=school_id,
        actor_user_id=actor_user_id,
        action="RETRY_OUTBOX_DELIVERY",
        resource_type="event_outbox",
        resource_id=str(row.id),
        request_id=request_id,
        outcome="SUCCESS",
    )
    db.commit()
    db.refresh(row)
    return OutboxRetryResponse(
        id=row.id,
        event_id=row.event_id,
        delivery_status=row.delivery_status,
        attempt_count=row.attempt_count,
        next_attempt_at=row.next_attempt_at,
        message="Outbox entry queued for immediate retry.",
    )
