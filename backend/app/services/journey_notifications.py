"""Intelligent journey lifecycle notification evaluation, priority, and suppression."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session, joinedload

from app.core.config import settings
from app.models import (
    GpsRecord,
    GpsValidationStatus,
    Schedule,
    Trip,
    TripEvent,
    TripStatus,
)
from app.schemas.eta import StopEtaPrediction
from app.services.geo import GpsFreshness, compute_freshness

PREPARATION_PRIORITY = ("BUS_NEARBY", "PROCEED_TO_STOP", "GET_READY")


def _insert_suppressed_stage(
    db: Session,
    *,
    logical_event_id: str,
    school_id: uuid.UUID,
    trip_id: uuid.UUID,
    stop_id: uuid.UUID,
    suppressed_stage: str,
    suppressed_by: str,
    now: datetime,
) -> None:
    """Persist a suppressed preparation stage without creating an outbox delivery."""
    stmt = (
        pg_insert(TripEvent)
        .values(
            id=uuid.uuid4(),
            logical_event_id=logical_event_id,
            school_id=school_id,
            trip_id=trip_id,
            stop_id=stop_id,
            event_type="PREPARATION_SUPPRESSED",
            event_timestamp=now,
            payload={
                "suppressed_stage": suppressed_stage,
                "suppressed_by": suppressed_by,
            },
        )
        .on_conflict_do_nothing(constraint="uq_events_logical_id")
    )
    db.execute(stmt)


def record_trip_started_event(
    db: Session,
    *,
    trip: Trip,
    now: datetime | None = None,
) -> TripEvent | None:
    """Emit a single deduplicated TRIP_STARTED event when a trip becomes ACTIVE."""
    from app.services.event_service import _create_event_with_outbox

    if trip.status != TripStatus.ACTIVE:
        return None

    ts = now or trip.started_at or datetime.now(timezone.utc)
    if ts.tzinfo is None:
        ts = ts.replace(tzinfo=timezone.utc)

    schedule = db.scalar(
        select(Schedule)
        .where(Schedule.id == trip.schedule_id)
        .options(joinedload(Schedule.bus))
    )
    bus_code = schedule.bus.bus_code if schedule and schedule.bus else "BUS"
    direction = schedule.shift.value if schedule else "MORNING"

    ev = _create_event_with_outbox(
        db,
        logical_event_id=f"{trip.id}-START",
        school_id=trip.school_id,
        trip_id=trip.id,
        stop_id=None,
        event_type="TRIP_STARTED",
        event_timestamp=ts,
        payload={
            "bus_code": bus_code,
            "direction": direction,
            "started_at": ts.isoformat(),
            "movement_verified": False,
        },
    )
    if ev is not None:
        db.commit()
    return ev


def evaluate_preparation_notifications(
    db: Session,
    *,
    trip: Trip,
    predictions: list[StopEtaPrediction],
    latest_gps: GpsRecord | None,
    bus_progress_m: float,
    stop_dist_m: dict[uuid.UUID, float],
    now: datetime | None = None,
) -> list[TripEvent]:
    """Evaluate GET_READY, PROCEED_TO_STOP, and BUS_NEARBY with priority and deduplication."""
    from app.services.event_service import _create_event_with_outbox

    if trip.status != TripStatus.ACTIVE or latest_gps is None:
        return []
    if latest_gps.validation_status != GpsValidationStatus.ACCEPTED:
        return []

    ts_now = now or datetime.now(timezone.utc)
    if ts_now.tzinfo is None:
        ts_now = ts_now.replace(tzinfo=timezone.utc)

    obs_ts = latest_gps.recorded_at
    if obs_ts.tzinfo is None:
        obs_ts = obs_ts.replace(tzinfo=timezone.utc)

    # Never emit preparation alerts from stale/outage/unavailable GPS or historical replays
    freshness, _ = compute_freshness(obs_ts, ts_now)
    if freshness != GpsFreshness.LIVE:
        return []

    created: list[TripEvent] = []
    for pred in predictions:
        if (
            not pred.eta_eligible
            or pred.arrived
            or pred.passed_without_confirmation
            or pred.stop_lifecycle_status not in ("UPCOMING", "APPROACHING")
        ):
            continue
        if pred.predicted_arrival is None or pred.remaining_time_seconds is None:
            continue
        if pred.remaining_time_seconds <= 0.0:
            continue

        target_d = stop_dist_m.get(pred.stop_id)
        if target_d is None:
            continue
        rem_forward_m = target_d - bus_progress_m
        if rem_forward_m <= 0.0:
            continue

        rem_sec = float(pred.remaining_time_seconds)
        hits = {
            "BUS_NEARBY": rem_forward_m <= settings.NOTIFICATION_BUS_NEARBY_METRES,
            "PROCEED_TO_STOP": rem_sec <= settings.NOTIFICATION_PROCEED_TO_STOP_MINUTES * 60.0,
            "GET_READY": rem_sec <= settings.NOTIFICATION_GET_READY_MINUTES * 60.0,
        }

        highest_stage = next(
            (stage for stage in PREPARATION_PRIORITY if hits[stage]), None
        )
        if highest_stage is None:
            continue

        logical_id = f"{trip.id}-{pred.stop_id}-{highest_stage}"
        rounded_mins = max(1, int(round(rem_sec / 60.0)))
        ev = _create_event_with_outbox(
            db,
            logical_event_id=logical_id,
            school_id=trip.school_id,
            trip_id=trip.id,
            stop_id=pred.stop_id,
            event_type=highest_stage,
            event_timestamp=ts_now,
            payload={
                "stop_name": pred.stop_name,
                "eta_minutes": rounded_mins,
                "remaining_distance_m": round(rem_forward_m, 1),
                "expected_arrival": pred.predicted_arrival.isoformat(),
            },
        )
        if ev is not None:
            created.append(ev)

        # Suppress any lower-priority stages that haven't been emitted yet
        highest_idx = PREPARATION_PRIORITY.index(highest_stage)
        for lower_stage in PREPARATION_PRIORITY[highest_idx + 1 :]:
            _insert_suppressed_stage(
                db,
                logical_event_id=f"{trip.id}-{pred.stop_id}-{lower_stage}",
                school_id=trip.school_id,
                trip_id=trip.id,
                stop_id=pred.stop_id,
                suppressed_stage=lower_stage,
                suppressed_by=highest_stage,
                now=ts_now,
            )

    if created:
        db.commit()
    else:
        db.flush()
    return created
