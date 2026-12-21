"""Route-specific schedule calibration and safe transactional approval service."""

from __future__ import annotations

import uuid
from datetime import datetime, time, timedelta, timezone
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload

from app.core.audit import record_access_log
from app.ml.feature_contract import time_of_day_bucket
from app.ml.runtime_service import runtime_ml_service
from app.models import (
    Route,
    RouteStop,
    Schedule,
    ScheduleCalibrationAudit,
    ScheduleStop,
    ShiftType,
    Trip,
    TripStatus,
)
from app.schemas.control_centre import (
    CalibrationSegmentPreviewOut,
    ScheduleCalibrationApplyResponse,
    ScheduleCalibrationAuditOut,
    ScheduleCalibrationPreviewItem,
    ScheduleCalibrationPreviewResponse,
)
from app.services.geo import get_directional_geometry_points, haversine_km

FALLBACK_MORNING_SPEED_KMH = 24.0
FALLBACK_EVENING_SPEED_KMH = 22.0
DEFAULT_DWELL_SECONDS = 60
MIN_DWELL_SECONDS = 30
MAX_DWELL_SECONDS = 120
MAX_REALISTIC_SPEED_KMH = 38.0


def calculate_segment_travel_seconds(
    distance_m: float,
    speed_kmh: float,
    min_duration_sec: int = 120,
) -> int:
    """Calculate segment travel seconds = distance_m / speed_mps, clamped to min_duration_sec."""
    safe_speed = max(5.0, float(speed_kmh))
    speed_mps = safe_speed / 3.6
    raw_seconds = max(0.0, float(distance_m)) / speed_mps
    return max(int(min_duration_sec), int(round(raw_seconds)))


def select_segment_reference_speed(
    stats_lookup: dict[str, dict[str, float]],
    *,
    route_code: str,
    direction: str,
    segment_idx: int,
    tod_bucket: str,
    fallback_speed_kmh: float,
) -> tuple[float, str, int]:
    """Select training-only historical segment speed and median dwell, with safe fallback."""
    candidates = [
        f"{route_code}|{direction}|{segment_idx}|{tod_bucket}",
        f"{route_code}|{direction}|{segment_idx}|MORNING_PEAK",
        f"{route_code}|{direction}|{segment_idx}|EVENING_PEAK",
        f"{route_code}|{direction}|{segment_idx}|MIDDAY",
    ]
    for idx, key in enumerate(candidates):
        entry = stats_lookup.get(key)
        if entry and float(entry.get("median_speed_kmh", 0.0)) > 0.0:
            speed = round(float(entry["median_speed_kmh"]), 2)
            raw_dwell = entry.get("median_dwell_sec")
            dwell = (
                max(MIN_DWELL_SECONDS, min(MAX_DWELL_SECONDS, int(round(float(raw_dwell)))))
                if raw_dwell is not None and float(raw_dwell) > 0.0
                else DEFAULT_DWELL_SECONDS
            )
            src = (
                "TRAINING_SEGMENT_STATS"
                if idx == 0
                else "TRAINING_SEGMENT_STATS_ALT_TOD"
            )
            return speed, src, dwell
    return round(float(fallback_speed_kmh), 2), "FALLBACK_NORMAL_SPEED", DEFAULT_DWELL_SECONDS


def _time_to_seconds(t: time) -> int:
    return t.hour * 3600 + t.minute * 60 + t.second


def _seconds_to_time(sec: int) -> time:
    wrapped = sec % 86400
    h = wrapped // 3600
    m = (wrapped % 3600) // 60
    s = wrapped % 60
    return time(hour=h, minute=m, second=s)


def _round_to_minute_seconds(sec: int) -> int:
    return int(round(sec / 60.0)) * 60


def _compute_segment_distances_m(schedule: Schedule) -> list[float]:
    pts = get_directional_geometry_points(
        schedule.route.geometry_points, schedule.shift
    )
    ordered_ss = sorted(schedule.schedule_stops, key=lambda x: x.stop_sequence)
    if not pts or not ordered_ss:
        return [0.0 for _ in ordered_ss]

    cum_m = [0.0]
    for i in range(len(pts) - 1):
        cum_m.append(
            cum_m[-1]
            + haversine_km(
                pts[i].latitude,
                pts[i].longitude,
                pts[i + 1].latitude,
                pts[i + 1].longitude,
            )
            * 1000.0
        )

    stop_cum = [0.0]
    for ss in ordered_ss:
        best_i = min(
            range(len(pts)),
            key=lambda i: haversine_km(
                ss.stop.latitude,
                ss.stop.longitude,
                pts[i].latitude,
                pts[i].longitude,
            ),
        )
        stop_cum.append(cum_m[best_i])

    return [max(0.0, stop_cum[i + 1] - stop_cum[i]) for i in range(len(ordered_ss))]


def _calibrate_single_schedule(
    schedule: Schedule,
    stats_lookup: dict[str, dict[str, float]],
    *,
    buffer_seconds_per_segment: int,
    min_segment_seconds: int,
    dwell_override_seconds: int | None,
) -> ScheduleCalibrationPreviewItem:
    ordered_ss = sorted(schedule.schedule_stops, key=lambda x: x.stop_sequence)
    seg_dists_m = _compute_segment_distances_m(schedule)
    direction = schedule.shift.value
    fallback_speed = (
        FALLBACK_MORNING_SPEED_KMH
        if schedule.shift == ShiftType.MORNING
        else FALLBACK_EVENING_SPEED_KMH
    )
    dep_hour = schedule.departure_time.hour
    tod_bucket = time_of_day_bucket(dep_hour)

    seg_specs: list[dict[str, Any]] = []
    for idx, ss in enumerate(ordered_ss):
        is_dest = idx == len(ordered_ss) - 1
        speed_kmh, speed_src, hist_dwell = select_segment_reference_speed(
            stats_lookup,
            route_code=schedule.route.route_code,
            direction=direction,
            segment_idx=idx,
            tod_bucket=tod_bucket,
            fallback_speed_kmh=fallback_speed,
        )
        travel_sec = calculate_segment_travel_seconds(
            seg_dists_m[idx],
            speed_kmh,
            min_duration_sec=min_segment_seconds,
        )
        dwell_sec = (
            0
            if is_dest
            else (
                max(0, int(dwell_override_seconds))
                if dwell_override_seconds is not None
                else hist_dwell
            )
        )
        buf_sec = max(0, int(buffer_seconds_per_segment))
        seg_specs.append(
            {
                "ss": ss,
                "is_dest": is_dest,
                "dist_m": seg_dists_m[idx],
                "speed_kmh": speed_kmh,
                "speed_src": speed_src,
                "travel_sec": travel_sec,
                "dwell_sec": dwell_sec,
                "buffer_sec": buf_sec,
            }
        )

    n = len(seg_specs)
    rec_arr_sec = [0] * n
    rec_dep_sec = [0] * n

    if schedule.shift == ShiftType.MORNING:
        # Backward from target school arrival time (keeps target school arrival exact)
        target_end_sec = _time_to_seconds(ordered_ss[-1].planned_arrival_time)
        cursor = target_end_sec
        for idx in range(n - 1, -1, -1):
            spec = seg_specs[idx]
            arr_s = target_end_sec if idx == n - 1 else _round_to_minute_seconds(cursor)
            if idx < n - 1 and arr_s + spec["dwell_sec"] >= rec_arr_sec[idx + 1]:
                arr_s = rec_arr_sec[idx + 1] - max(60, _round_to_minute_seconds(spec["dwell_sec"]) + 60)
            rec_arr_sec[idx] = arr_s
            rec_dep_sec[idx] = arr_s + (
                0 if spec["is_dest"] else _round_to_minute_seconds(spec["dwell_sec"])
            )
            cursor = arr_s - (spec["travel_sec"] + spec["buffer_sec"])
            if idx > 0:
                cursor -= seg_specs[idx - 1]["dwell_sec"]
        rec_start_sec = _round_to_minute_seconds(cursor)
        if rec_start_sec >= rec_arr_sec[0]:
            rec_start_sec = rec_arr_sec[0] - 60
    else:
        # Forward from school departure time (preserve evening origin & stop order)
        rec_start_sec = _time_to_seconds(schedule.departure_time)
        fwd = rec_start_sec
        for idx in range(n):
            spec = seg_specs[idx]
            fwd += spec["travel_sec"] + spec["buffer_sec"]
            rec_arr_sec[idx] = _round_to_minute_seconds(fwd)
            if idx > 0 and rec_arr_sec[idx] <= rec_dep_sec[idx - 1]:
                rec_arr_sec[idx] = rec_dep_sec[idx - 1] + 60
            rec_dep_sec[idx] = rec_arr_sec[idx] + (
                0 if spec["is_dest"] else _round_to_minute_seconds(spec["dwell_sec"])
            )
            fwd = rec_arr_sec[idx] + spec["dwell_sec"]

    cur_dep_sec = _time_to_seconds(schedule.departure_time)
    cur_end_sec = _time_to_seconds(ordered_ss[-1].planned_arrival_time)
    prev_cur_sec = cur_dep_sec

    warnings: list[str] = []
    segments_out: list[CalibrationSegmentPreviewOut] = []
    for idx, spec in enumerate(seg_specs):
        ss = spec["ss"]
        cur_arr_sec = _time_to_seconds(ss.planned_arrival_time)
        cur_win_sec = max(1, cur_arr_sec - prev_cur_sec)
        cur_req_kmh = round((spec["dist_m"] / 1000.0) / (cur_win_sec / 3600.0), 1)
        if cur_req_kmh > MAX_REALISTIC_SPEED_KMH:
            warnings.append(
                f"Seg {idx} ({ss.stop.name}) requires {cur_req_kmh:.1f} km/h "
                f"for {spec['dist_m']/1000.0:.2f} km in {cur_win_sec/60.0:.0f} min."
            )
        prev_cur_sec = cur_arr_sec

        rec_arr_t = _seconds_to_time(rec_arr_sec[idx])
        rec_dep_t = _seconds_to_time(rec_dep_sec[idx])
        segments_out.append(
            CalibrationSegmentPreviewOut(
                stop_id=ss.stop_id,
                stop_sequence=ss.stop_sequence,
                stop_name=ss.stop.name,
                is_destination=spec["is_dest"],
                segment_distance_km=round(spec["dist_m"] / 1000.0, 2),
                historical_speed_kmh=spec["speed_kmh"],
                speed_source=spec["speed_src"],
                current_required_speed_kmh=cur_req_kmh,
                current_arrival_time=ss.planned_arrival_time,
                recommended_arrival_time=rec_arr_t,
                recommended_departure_time=rec_dep_t,
                arrival_diff_minutes=round((rec_arr_sec[idx] - cur_arr_sec) / 60.0, 1),
                recommended_travel_seconds=spec["travel_sec"],
                dwell_seconds=spec["dwell_sec"],
                buffer_seconds=spec["buffer_sec"],
            )
        )

    rec_dep_time = _seconds_to_time(rec_start_sec)
    rec_end_sec = rec_arr_sec[-1] if rec_arr_sec else rec_start_sec
    rec_end_time = _seconds_to_time(rec_end_sec)

    return ScheduleCalibrationPreviewItem(
        schedule_id=schedule.id,
        schedule_code=schedule.schedule_code,
        bus_code=schedule.bus.bus_code,
        route_code=schedule.route.route_code,
        route_name=schedule.route.name,
        shift=schedule.shift,
        current_departure_time=schedule.departure_time,
        recommended_departure_time=rec_dep_time,
        departure_diff_minutes=round((rec_start_sec - cur_dep_sec) / 60.0, 1),
        current_end_time=ordered_ss[-1].planned_arrival_time,
        recommended_end_time=rec_end_time,
        end_diff_minutes=round((rec_end_sec - cur_end_sec) / 60.0, 1),
        current_duration_minutes=round((cur_end_sec - cur_dep_sec) / 60.0, 1),
        recommended_duration_minutes=round((rec_end_sec - rec_start_sec) / 60.0, 1),
        total_distance_km=round(sum(seg_dists_m) / 1000.0, 2),
        current_feasible=len(warnings) == 0,
        feasibility_warnings=warnings,
        segments=segments_out,
    )


def build_schedule_calibration_preview(
    db: Session,
    *,
    school_id: uuid.UUID,
    buffer_seconds_per_segment: int = 30,
    min_segment_seconds: int = 120,
    dwell_override_seconds: int | None = None,
    schedule_ids: list[uuid.UUID] | None = None,
) -> ScheduleCalibrationPreviewResponse:
    runtime_ml_service.ensure_loaded()
    stats = runtime_ml_service.segment_stats

    stmt = (
        select(Schedule)
        .where(Schedule.school_id == school_id)
        .options(
            joinedload(Schedule.bus),
            joinedload(Schedule.route).joinedload(Route.geometry_points),
            joinedload(Schedule.schedule_stops).joinedload(ScheduleStop.stop),
        )
        .order_by(Schedule.schedule_code)
    )
    if schedule_ids:
        stmt = stmt.where(Schedule.id.in_(schedule_ids))

    schedules = db.scalars(stmt).unique().all()
    items = [
        _calibrate_single_schedule(
            s,
            stats,
            buffer_seconds_per_segment=buffer_seconds_per_segment,
            min_segment_seconds=min_segment_seconds,
            dwell_override_seconds=dwell_override_seconds,
        )
        for s in schedules
    ]

    return ScheduleCalibrationPreviewResponse(
        generated_at=datetime.now(timezone.utc),
        buffer_seconds_per_segment=buffer_seconds_per_segment,
        min_segment_seconds=min_segment_seconds,
        dwell_override_seconds=dwell_override_seconds,
        fallback_morning_speed_kmh=FALLBACK_MORNING_SPEED_KMH,
        fallback_evening_speed_kmh=FALLBACK_EVENING_SPEED_KMH,
        schedules=items,
    )


def apply_schedule_calibration(
    db: Session,
    *,
    school_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    request_id: str,
    confirm_apply: bool,
    schedule_ids: list[uuid.UUID] | None = None,
    buffer_seconds_per_segment: int = 30,
    min_segment_seconds: int = 120,
    dwell_override_seconds: int | None = None,
) -> ScheduleCalibrationApplyResponse:
    if not confirm_apply:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Explicit confirmation (confirm_apply=true) is required to update schedules.",
        )

    preview = build_schedule_calibration_preview(
        db,
        school_id=school_id,
        buffer_seconds_per_segment=buffer_seconds_per_segment,
        min_segment_seconds=min_segment_seconds,
        dwell_override_seconds=dwell_override_seconds,
        schedule_ids=schedule_ids,
    )
    if not preview.schedules:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="No matching schedules found"
        )

    active_trips_count = int(
        db.scalar(
            select(func.count(Trip.id)).where(
                Trip.school_id == school_id,
                Trip.status == TripStatus.ACTIVE,
            )
        )
        or 0
    )
    completed_trips_count = int(
        db.scalar(
            select(func.count(Trip.id)).where(
                Trip.school_id == school_id,
                Trip.status == TripStatus.COMPLETED,
            )
        )
        or 0
    )

    applied_codes: list[str] = []
    audit_ids: list[uuid.UUID] = []

    for item in preview.schedules:
        sched = db.scalar(
            select(Schedule)
            .where(Schedule.id == item.schedule_id, Schedule.school_id == school_id)
            .options(joinedload(Schedule.schedule_stops))
        )
        if sched is None:
            continue

        prev_dep = sched.departure_time
        ordered_ss = sorted(sched.schedule_stops, key=lambda x: x.stop_sequence)
        prev_snapshot = [
            {
                "stop_id": str(ss.stop_id),
                "stop_sequence": ss.stop_sequence,
                "planned_arrival_time": ss.planned_arrival_time.strftime("%H:%M:%S"),
            }
            for ss in ordered_ss
        ]

        rec_by_stop = {seg.stop_id: seg for seg in item.segments}
        new_snapshot: list[dict[str, Any]] = []
        sched.departure_time = item.recommended_departure_time
        for ss in ordered_ss:
            rec_seg = rec_by_stop.get(ss.stop_id)
            if rec_seg is not None:
                ss.planned_arrival_time = rec_seg.recommended_arrival_time
            new_snapshot.append(
                {
                    "stop_id": str(ss.stop_id),
                    "stop_sequence": ss.stop_sequence,
                    "planned_arrival_time": ss.planned_arrival_time.strftime("%H:%M:%S"),
                }
            )

        audit = ScheduleCalibrationAudit(
            school_id=school_id,
            schedule_id=sched.id,
            applied_by_user_id=actor_user_id,
            previous_departure_time=prev_dep,
            new_departure_time=sched.departure_time,
            previous_stops_snapshot=prev_snapshot,
            new_stops_snapshot=new_snapshot,
            calibration_params={
                "buffer_seconds_per_segment": buffer_seconds_per_segment,
                "min_segment_seconds": min_segment_seconds,
                "dwell_override_seconds": dwell_override_seconds,
            },
        )
        db.add(audit)
        db.flush()
        audit_ids.append(audit.id)
        applied_codes.append(sched.schedule_code)

        record_access_log(
            db,
            school_id=school_id,
            actor_user_id=actor_user_id,
            action="APPLY_SCHEDULE_CALIBRATION",
            resource_type="schedule",
            resource_id=str(sched.id),
            request_id=request_id,
            outcome="SUCCESS",
        )

    db.commit()

    return ScheduleCalibrationApplyResponse(
        applied_count=len(applied_codes),
        applied_schedule_codes=applied_codes,
        active_trips_unaffected=active_trips_count,
        completed_trips_unaffected=completed_trips_count,
        audit_ids=audit_ids,
        message=(
            f"Calibrated {len(applied_codes)} schedule(s) for future trips. "
            f"{active_trips_count} active and {completed_trips_count} completed trip snapshots remain unchanged."
        ),
    )


def list_schedule_calibration_audits(
    db: Session, school_id: uuid.UUID, limit: int = 20
) -> list[ScheduleCalibrationAuditOut]:
    rows = db.scalars(
        select(ScheduleCalibrationAudit)
        .where(ScheduleCalibrationAudit.school_id == school_id)
        .order_by(ScheduleCalibrationAudit.created_at.desc())
        .limit(limit)
    ).all()
    sched_codes = {
        s.id: s.schedule_code
        for s in db.scalars(
            select(Schedule).where(Schedule.school_id == school_id)
        ).all()
    }
    return [
        ScheduleCalibrationAuditOut(
            id=r.id,
            schedule_id=r.schedule_id,
            schedule_code=sched_codes.get(r.schedule_id),
            previous_departure_time=r.previous_departure_time,
            new_departure_time=r.new_departure_time,
            calibration_params=r.calibration_params,
            created_at=r.created_at,
        )
        for r in rows
    ]
