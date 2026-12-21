"""Stop-based ETA prediction service with LightGBM, historical fallback, and caching."""

from __future__ import annotations

import json
import logging
import math
import uuid
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.core.config import settings
from app.core.redis_client import get_redis_client
from app.ml.baseline import compute_anchored_eta, compute_baseline_remaining_time
from app.ml.feature_contract import project_gps_onto_route, time_of_day_bucket
from app.ml.runtime_service import build_runtime_feature_row, runtime_ml_service
from app.models import (
    EtaPrediction,
    GpsRecord,
    GpsValidationStatus,
    Route,
    Schedule,
    ShiftType,
    Stop,
    Trip,
    TripStatus,
    TripStop,
)
from app.schemas.eta import StopEtaPrediction
from app.services.geo import (
    GpsFreshness,
    compute_freshness,
    get_directional_geometry_points,
    haversine_km,
)

logger = logging.getLogger(__name__)
IST = ZoneInfo("Asia/Kolkata")
ETA_CACHE_KEY_PREFIX = "eta:latest:"
ETA_CACHE_TTL_SEC = 7200


def _eta_cache_key(trip_id: uuid.UUID) -> str:
    return f"{ETA_CACHE_KEY_PREFIX}{trip_id}"


def invalidate_eta_cache(trip_id: uuid.UUID) -> None:
    try:
        client = get_redis_client()
        try:
            client.delete(_eta_cache_key(trip_id))
        finally:
            client.close()
    except Exception:
        pass


def get_cached_trip_etas(trip_id: uuid.UUID) -> list[dict] | None:
    try:
        client = get_redis_client()
        try:
            raw = client.get(_eta_cache_key(trip_id))
            if not raw:
                return None
            return json.loads(raw)
        finally:
            client.close()
    except Exception:
        return None


def _store_cached_trip_etas(
    trip_id: uuid.UUID, predictions: list[StopEtaPrediction]
) -> None:
    try:
        client = get_redis_client()
        try:
            payload = [p.model_dump(mode="json") for p in predictions]
            client.setex(
                _eta_cache_key(trip_id), ETA_CACHE_TTL_SEC, json.dumps(payload)
            )
        finally:
            client.close()
    except Exception:
        pass


def _route_waypoints_and_distances(
    schedule: Schedule,
) -> tuple[list[tuple[float, float]], list[float], list[int]]:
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
    stop_wp_indices = list(range(len(waypoints)))
    return waypoints, cum_m, stop_wp_indices


def compute_and_store_trip_etas(
    db: Session,
    *,
    trip: Trip,
    now: datetime | None = None,
    source_gps: GpsRecord | None = None,
    persist_rows: bool = True,
    force_recompute: bool = False,
) -> list[StopEtaPrediction]:
    """Compute stop-based ETAs for upcoming unreached stops on an active trip."""
    pred_now = now or datetime.now(timezone.utc)
    if pred_now.tzinfo is None:
        pred_now = pred_now.replace(tzinfo=timezone.utc)

    schedule = db.scalar(
        select(Schedule)
        .where(Schedule.id == trip.schedule_id)
        .options(
            joinedload(Schedule.route).joinedload(Route.geometry_points),
        )
    )
    if schedule is None or not schedule.route.geometry_points:
        return []

    trip_stops = db.scalars(
        select(TripStop)
        .where(TripStop.trip_id == trip.id)
        .order_by(TripStop.stop_sequence.asc())
    ).all()
    if not trip_stops:
        return []
    stop_map = {
        s.id: s
        for s in db.scalars(
            select(Stop).where(Stop.id.in_([ts.stop_id for ts in trip_stops]))
        ).all()
    }

    # Latest accepted GPS observation is the anchor
    latest_gps = source_gps or db.scalar(
        select(GpsRecord)
        .where(
            GpsRecord.trip_id == trip.id,
            GpsRecord.validation_status == GpsValidationStatus.ACCEPTED,
        )
        .order_by(GpsRecord.recorded_at.desc(), GpsRecord.sequence_number.desc())
        .limit(1)
    )

    obs_ts: datetime | None = None
    if latest_gps is not None:
        obs_ts = latest_gps.recorded_at
        if obs_ts.tzinfo is None:
            obs_ts = obs_ts.replace(tzinfo=timezone.utc)

    # Prevent older late GPS from overwriting a newer cached prediction state
    cached_before = get_cached_trip_etas(trip.id)
    if cached_before and obs_ts is not None and not force_recompute:
        prev_obs_strs = [
            c.get("observation_timestamp")
            for c in cached_before
            if c.get("observation_timestamp")
        ]
        if prev_obs_strs:
            prev_obs_dt = datetime.fromisoformat(prev_obs_strs[0].replace("Z", "+00:00"))
            if obs_ts < prev_obs_dt:
                return [StopEtaPrediction(**c) for c in cached_before]

    freshness, age_sec = compute_freshness(obs_ts, pred_now)
    predictor = runtime_ml_service.ensure_loaded()
    stats_lookup = runtime_ml_service.segment_stats

    waypoints, cum_m, stop_wp_indices = _route_waypoints_and_distances(schedule)
    route_code = schedule.route.route_code
    direction = schedule.shift.value

    orig_sched_dep = datetime.combine(
        trip.service_date, schedule.departure_time, tzinfo=IST
    ).astimezone(timezone.utc)
    if trip.simulation_mode == "DEMONSTRATION" and trip.effective_departure_at is not None:
        sched_dep = trip.effective_departure_at
        if sched_dep.tzinfo is None:
            sched_dep = sched_dep.replace(tzinfo=timezone.utc)
    else:
        sched_dep = orig_sched_dep
    actual_dep = trip.started_at or sched_dep
    if actual_dep.tzinfo is None:
        actual_dep = actual_dep.replace(tzinfo=timezone.utc)

    feature_obs_ts = obs_ts
    if (
        obs_ts is not None
        and trip.simulation_mode == "DEMONSTRATION"
    ):
        feature_obs_ts = orig_sched_dep + (obs_ts - sched_dep)

    # Recent accepted speeds for LIVE ML features (received on or before latest_gps)
    recent_speeds: list[float] = []
    if latest_gps is not None:
        recent_recs = db.scalars(
            select(GpsRecord)
            .where(
                GpsRecord.trip_id == trip.id,
                GpsRecord.validation_status == GpsValidationStatus.ACCEPTED,
                GpsRecord.received_at <= latest_gps.received_at,
                GpsRecord.recorded_at <= obs_ts,
            )
            .order_by(GpsRecord.recorded_at.desc(), GpsRecord.sequence_number.desc())
            .limit(5)
        ).all()
        recent_speeds = [float(r.speed_kmh) for r in recent_recs]

    # Pre-project bus position once
    bus_progress_m = 0.0
    if latest_gps is not None:
        _, bus_progress_m, _ = project_gps_onto_route(
            latest_gps.latitude, latest_gps.longitude, waypoints, cum_m
        )

    predictions: list[StopEtaPrediction] = []
    ml_candidate_indices: list[int] = []
    ml_feature_rows: list[dict] = []
    baseline_secs: list[float | None] = []

    state_rev = int(latest_gps.sequence_number) if latest_gps is not None else 0

    for idx, ts in enumerate(trip_stops):
        sched_arr = ts.scheduled_arrival_at
        if sched_arr.tzinfo is None:
            sched_arr = sched_arr.replace(tzinfo=timezone.utc)

        if ts.actual_arrival_at is not None or ts.lifecycle_status == "ARRIVED_CONFIRMED":
            act_arr = ts.actual_arrival_at or pred_now
            if act_arr.tzinfo is None:
                act_arr = act_arr.replace(tzinfo=timezone.utc)
            predictions.append(
                StopEtaPrediction(
                    bus_id=trip.bus_id,
                    trip_id=trip.id,
                    stop_id=ts.stop_id,
                    stop_name=stop_map[ts.stop_id].name if ts.stop_id in stop_map else None,
                    stop_order=ts.stop_sequence,
                    scheduled_arrival=sched_arr,
                    predicted_arrival=act_arr,
                    remaining_time_seconds=0.0,
                    observation_timestamp=obs_ts,
                    prediction_timestamp=pred_now,
                    gps_age_seconds=age_sec,
                    data_freshness=freshness.value,
                    prediction_method="UNAVAILABLE",
                    model_version=None,
                    confidence="HIGH",
                    delay_minutes=round((act_arr - sched_arr).total_seconds() / 60.0, 2),
                    delay_flag=(act_arr - sched_arr).total_seconds()
                    > settings.DELAY_THRESHOLD_SECONDS,
                    arrived=True,
                    actual_arrival=act_arr,
                    stop_lifecycle_status="ARRIVED_CONFIRMED",
                    eta_eligible=False,
                    passed_without_confirmation=False,
                    reconciled_from_gps_outage=bool(ts.reconciled_from_gps_outage),
                    state_revision=state_rev,
                )
            )
            baseline_secs.append(None)
            continue

        stop_obj = stop_map.get(ts.stop_id)
        if stop_obj is not None and waypoints:
            wp_idx = min(
                range(len(waypoints)),
                key=lambda i: haversine_km(
                    stop_obj.latitude, stop_obj.longitude, waypoints[i][0], waypoints[i][1]
                ),
            )
        else:
            wp_idx = min(max(0, ts.stop_sequence - 1), len(cum_m) - 1)
        target_stop_dist_m = cum_m[wp_idx]

        is_passed_unconfirmed = ts.lifecycle_status == "PASSED_UNCONFIRMED" or (
            latest_gps is not None and bus_progress_m > target_stop_dist_m + 150.0
        )
        if is_passed_unconfirmed:
            predictions.append(
                StopEtaPrediction(
                    bus_id=trip.bus_id,
                    trip_id=trip.id,
                    stop_id=ts.stop_id,
                    stop_name=stop_map[ts.stop_id].name if ts.stop_id in stop_map else None,
                    stop_order=ts.stop_sequence,
                    scheduled_arrival=sched_arr,
                    predicted_arrival=None,
                    remaining_time_seconds=None,
                    observation_timestamp=obs_ts,
                    prediction_timestamp=pred_now,
                    gps_age_seconds=age_sec,
                    data_freshness=freshness.value,
                    prediction_method="UNAVAILABLE",
                    model_version=None,
                    confidence="UNAVAILABLE",
                    delay_minutes=None,
                    delay_flag=None,
                    is_estimate=False,
                    is_approximate=False,
                    awaiting_confirmation=False,
                    arrived=False,
                    actual_arrival=None,
                    stop_lifecycle_status="PASSED_UNCONFIRMED",
                    eta_eligible=False,
                    passed_without_confirmation=True,
                    reconciled_from_gps_outage=bool(ts.reconciled_from_gps_outage),
                    state_revision=state_rev,
                )
            )
            baseline_secs.append(None)
            continue

        lifecycle_now = (
            "APPROACHING"
            if (
                latest_gps is not None
                and 0.0 < (target_stop_dist_m - bus_progress_m) <= 500.0
            )
            else "UPCOMING"
        )

        if latest_gps is None or obs_ts is None or freshness == GpsFreshness.UNAVAILABLE:
            predictions.append(
                StopEtaPrediction(
                    bus_id=trip.bus_id,
                    trip_id=trip.id,
                    stop_id=ts.stop_id,
                    stop_name=stop_map[ts.stop_id].name if ts.stop_id in stop_map else None,
                    stop_order=ts.stop_sequence,
                    scheduled_arrival=sched_arr,
                    predicted_arrival=None,
                    remaining_time_seconds=None,
                    observation_timestamp=obs_ts,
                    prediction_timestamp=pred_now,
                    gps_age_seconds=age_sec,
                    data_freshness=freshness.value,
                    prediction_method="UNAVAILABLE",
                    model_version=None,
                    confidence="UNAVAILABLE",
                    delay_minutes=None,
                    delay_flag=None,
                    is_estimate=False,
                    is_approximate=False,
                    stop_lifecycle_status=lifecycle_now,
                    eta_eligible=True,
                    state_revision=state_rev,
                )
            )
            baseline_secs.append(None)
            continue

        if freshness == GpsFreshness.LIVE and predictor is not None:
            feat_row, b_sec, _ = build_runtime_feature_row(
                route_code=route_code,
                direction=direction,
                obs_lat=latest_gps.latitude,
                obs_lon=latest_gps.longitude,
                obs_speed_kmh=latest_gps.speed_kmh,
                recent_speeds_kmh=recent_speeds,
                obs_timestamp=obs_ts,
                actual_departure=actual_dep,
                scheduled_departure=sched_dep,
                target_stop_order=ts.stop_sequence,
                target_stop_distance_m=target_stop_dist_m,
                waypoints=waypoints,
                cumulative_distances_m=cum_m,
                stop_waypoint_indices=stop_wp_indices,
                stats_lookup=stats_lookup,
                feature_obs_timestamp=feature_obs_ts,
            )
            ml_candidate_indices.append(idx)
            ml_feature_rows.append(feat_row)
            baseline_secs.append(b_sec)
            predictions.append(
                StopEtaPrediction(
                    bus_id=trip.bus_id,
                    trip_id=trip.id,
                    stop_id=ts.stop_id,
                    stop_name=stop_map[ts.stop_id].name if ts.stop_id in stop_map else None,
                    stop_order=ts.stop_sequence,
                    scheduled_arrival=sched_arr,
                    observation_timestamp=obs_ts,
                    prediction_timestamp=pred_now,
                    gps_age_seconds=age_sec,
                    data_freshness=freshness.value,
                    prediction_method="LIGHTGBM",
                    model_version=runtime_ml_service.model_version,
                    confidence="HIGH",
                    is_estimate=False,
                    is_approximate=(max(0.0, target_stop_dist_m - bus_progress_m) > 3000.0),
                    stop_lifecycle_status=lifecycle_now,
                    eta_eligible=True,
                    state_revision=state_rev,
                )
            )
        else:
            clock_for_tod = feature_obs_ts or obs_ts
            tod = time_of_day_bucket(clock_for_tod.astimezone(IST).hour)
            b_sec, _ = compute_baseline_remaining_time(
                route_code=route_code,
                direction=direction,
                tod_bucket=tod,
                bus_progress_m=bus_progress_m,
                target_stop_distance_m=target_stop_dist_m,
                cumulative_distances_m=cum_m,
                stop_waypoint_indices=stop_wp_indices,
                stats_lookup=stats_lookup,
            )
            b_sec = max(0.0, float(b_sec)) if math.isfinite(b_sec) else 0.0
            anchored_arr = compute_anchored_eta(obs_ts, b_sec)
            rem_from_now = max(0.0, (anchored_arr - pred_now).total_seconds())
            awaiting = anchored_arr <= pred_now
            delay_sec = (anchored_arr - sched_arr).total_seconds()
            is_delayed = delay_sec > settings.DELAY_THRESHOLD_SECONDS
            method = (
                "LOW_CONFIDENCE_FALLBACK"
                if freshness == GpsFreshness.EXTENDED_OUTAGE
                else "HISTORICAL_FALLBACK"
            )
            conf = "LOW" if freshness == GpsFreshness.EXTENDED_OUTAGE else "MEDIUM"
            predictions.append(
                StopEtaPrediction(
                    bus_id=trip.bus_id,
                    trip_id=trip.id,
                    stop_id=ts.stop_id,
                    stop_name=stop_map[ts.stop_id].name if ts.stop_id in stop_map else None,
                    stop_order=ts.stop_sequence,
                    scheduled_arrival=sched_arr,
                    predicted_arrival=anchored_arr,
                    remaining_time_seconds=round(rem_from_now, 2),
                    observation_timestamp=obs_ts,
                    prediction_timestamp=pred_now,
                    gps_age_seconds=age_sec,
                    data_freshness=freshness.value,
                    prediction_method=method,
                    model_version=None,
                    confidence=conf,
                    delay_minutes=round(delay_sec / 60.0, 2),
                    delay_flag=is_delayed,
                    is_estimate=True,
                    is_approximate=True,
                    awaiting_confirmation=awaiting,
                    stop_lifecycle_status=lifecycle_now,
                    eta_eligible=True,
                    state_revision=state_rev,
                )
            )
            baseline_secs.append(b_sec)

    # Batch inference for all LIVE ML candidates
    if ml_candidate_indices and predictor is not None:
        import pandas as pd

        batch_df = pd.DataFrame(ml_feature_rows)
        batch_preds = predictor.predict_batch(batch_df)
        for cand_pos, pred_idx in enumerate(ml_candidate_indices):
            rem_sec = float(batch_preds[cand_pos])
            if not math.isfinite(rem_sec) or rem_sec < 0.0:
                rem_sec = float(baseline_secs[pred_idx] or 0.0)
            p = predictions[pred_idx]
            pred_arr = compute_anchored_eta(obs_ts, rem_sec)  # type: ignore[arg-type]
            delay_sec = (
                (pred_arr - p.scheduled_arrival).total_seconds()
                if p.scheduled_arrival is not None
                else 0.0
            )
            p.remaining_time_seconds = round(rem_sec, 2)
            p.predicted_arrival = pred_arr
            p.awaiting_confirmation = pred_arr <= pred_now
            p.delay_minutes = round(delay_sec / 60.0, 2)
            p.delay_flag = delay_sec > settings.DELAY_THRESHOLD_SECONDS

    if persist_rows:
        for p in predictions:
            if not p.eta_eligible or p.arrived or p.passed_without_confirmation:
                continue
            db.add(
                EtaPrediction(
                    school_id=trip.school_id,
                    trip_id=trip.id,
                    target_stop_id=p.stop_id,
                    source_gps_record_id=latest_gps.id if latest_gps else None,
                    model_version=p.model_version,
                    prediction_timestamp=p.prediction_timestamp,
                    observation_timestamp=p.observation_timestamp,
                    predicted_arrival=p.predicted_arrival,
                    predicted_remaining_seconds=p.remaining_time_seconds,
                    prediction_method=p.prediction_method,
                    gps_freshness=p.data_freshness,
                    qualitative_confidence=p.confidence,
                    scheduled_arrival=p.scheduled_arrival,
                    delay_minutes=p.delay_minutes,
                    delay_flag=p.delay_flag,
                )
            )
        db.commit()

    _store_cached_trip_etas(trip.id, predictions)
    return predictions
