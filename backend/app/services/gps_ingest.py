from datetime import datetime, timezone

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.ml.feature_contract import project_gps_onto_route
from app.models import Bus, GpsRecord, GpsValidationStatus, Trip, TripStatus
from app.schemas.gps import GpsIngestRequest, GpsIngestResponse
from app.services.eta_service import compute_and_store_trip_etas
from app.services.event_service import record_delay_events_from_etas
from app.services.geo import GpsFreshness, compute_freshness, haversine_km
from app.services.gps_cache import publish_trip_event, update_latest_gps_cache
from app.services.journey_notifications import evaluate_preparation_notifications
from app.services.stop_reconciliation import (
    _route_geometry_and_stop_distances,
    reconcile_trip_stops_from_gps_history,
)


def _is_same_payload(existing: GpsRecord, payload: GpsIngestRequest) -> bool:
    ex_ts = existing.recorded_at
    if ex_ts.tzinfo is None:
        ex_ts = ex_ts.replace(tzinfo=timezone.utc)
    in_ts = payload.timestamp
    if in_ts.tzinfo is None:
        in_ts = in_ts.replace(tzinfo=timezone.utc)

    return (
        abs(existing.latitude - payload.latitude) < 1e-6
        and abs(existing.longitude - payload.longitude) < 1e-6
        and abs(existing.speed_kmh - payload.speed_kmh) < 1e-3
        and abs((ex_ts - in_ts).total_seconds()) < 0.001
    )


def _validate_gps_payload(
    db: Session, payload: GpsIngestRequest, now: datetime
) -> tuple[GpsValidationStatus, str | None]:
    if not (-90.0 <= payload.latitude <= 90.0) or not (-180.0 <= payload.longitude <= 180.0):
        return GpsValidationStatus.QUARANTINED, "Coordinates out of WGS84 bounds"

    if payload.speed_kmh < 0.0 or payload.speed_kmh > settings.GPS_MAX_SPEED_KMH:
        return (
            GpsValidationStatus.QUARANTINED,
            f"Speed {payload.speed_kmh} km/h outside [0, {settings.GPS_MAX_SPEED_KMH}]",
        )

    if payload.timestamp.tzinfo is None:
        return GpsValidationStatus.QUARANTINED, "Timestamp must be timezone-aware"

    rec_utc = payload.timestamp.astimezone(timezone.utc)
    if (rec_utc - now).total_seconds() > settings.GPS_FUTURE_TOLERANCE_SECONDS:
        return GpsValidationStatus.QUARANTINED, "Future timestamp exceeds tolerance"

    # Compare against chronological historical neighbours (supports valid late observations)
    prev_rec = db.scalar(
        select(GpsRecord)
        .where(
            GpsRecord.trip_id == payload.trip_id,
            GpsRecord.validation_status == GpsValidationStatus.ACCEPTED,
            GpsRecord.recorded_at <= rec_utc,
        )
        .order_by(GpsRecord.recorded_at.desc(), GpsRecord.sequence_number.desc())
        .limit(1)
    )
    next_rec = db.scalar(
        select(GpsRecord)
        .where(
            GpsRecord.trip_id == payload.trip_id,
            GpsRecord.validation_status == GpsValidationStatus.ACCEPTED,
            GpsRecord.recorded_at > rec_utc,
        )
        .order_by(GpsRecord.recorded_at.asc(), GpsRecord.sequence_number.asc())
        .limit(1)
    )

    for neighbor in (prev_rec, next_rec):
        if neighbor is None:
            continue
        nb_ts = neighbor.recorded_at
        if nb_ts.tzinfo is None:
            nb_ts = nb_ts.replace(tzinfo=timezone.utc)
        elapsed_sec = abs((rec_utc - nb_ts).total_seconds())
        dist_km = haversine_km(
            neighbor.latitude, neighbor.longitude, payload.latitude, payload.longitude
        )
        # Allow tiny GPS jitter (<100m) on near-simultaneous timestamps
        if dist_km > 0.1:
            effective_hours = max(elapsed_sec, 1.0) / 3600.0
            implied_speed = dist_km / effective_hours
            if implied_speed > settings.GPS_MAX_JUMP_SPEED_KMH:
                return (
                    GpsValidationStatus.QUARANTINED,
                    f"Implausible geographic jump ({implied_speed:.1f} km/h over {dist_km:.2f} km)",
                )

    return GpsValidationStatus.ACCEPTED, None


def ingest_gps_observation(
    db: Session,
    *,
    payload: GpsIngestRequest,
    expected_school_id,
) -> GpsIngestResponse:
    """Validate, deduplicate, persist, and publish a GPS observation."""
    bus = db.scalar(
        select(Bus).where(Bus.id == payload.bus_id, Bus.school_id == expected_school_id)
    )
    if bus is None or not bus.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Bus not authorised for this credential",
        )

    trip = db.scalar(
        select(Trip).where(
            Trip.id == payload.trip_id,
            Trip.bus_id == payload.bus_id,
            Trip.school_id == expected_school_id,
        )
    )
    if trip is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Trip not found for specified bus",
        )
    if trip.status != TripStatus.ACTIVE:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Trip is not active (status={trip.status.value})",
        )

    # Check duplicate / conflicting sequence number before inserting
    existing = db.scalar(
        select(GpsRecord).where(
            GpsRecord.trip_id == payload.trip_id,
            GpsRecord.sequence_number == payload.sequence_number,
        )
    )
    if existing is not None:
        if _is_same_payload(existing, payload):
            return GpsIngestResponse(
                status="DUPLICATE_IGNORED",
                record_id=existing.id,
                validation_status=existing.validation_status,
                rejection_reason=existing.rejection_reason,
                cache_updated=False,
            )
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Conflicting payload for existing sequence_number",
        )

    now = datetime.now(timezone.utc)
    val_status, reason = _validate_gps_payload(db, payload, now)

    rec_ts = (
        payload.timestamp.astimezone(timezone.utc)
        if payload.timestamp.tzinfo is not None
        else payload.timestamp.replace(tzinfo=timezone.utc)
    )

    record = GpsRecord(
        school_id=trip.school_id,
        bus_id=trip.bus_id,
        trip_id=trip.id,
        sequence_number=payload.sequence_number,
        latitude=payload.latitude,
        longitude=payload.longitude,
        speed_kmh=payload.speed_kmh,
        recorded_at=rec_ts,
        received_at=now,
        validation_status=val_status,
        rejection_reason=reason,
    )
    db.add(record)

    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        concurrent = db.scalar(
            select(GpsRecord).where(
                GpsRecord.trip_id == payload.trip_id,
                GpsRecord.sequence_number == payload.sequence_number,
            )
        )
        if concurrent is not None and _is_same_payload(concurrent, payload):
            return GpsIngestResponse(
                status="DUPLICATE_IGNORED",
                record_id=concurrent.id,
                validation_status=concurrent.validation_status,
                rejection_reason=concurrent.rejection_reason,
                cache_updated=False,
            )
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Conflicting payload for existing sequence_number",
        )

    db.refresh(record)

    cache_updated = False
    if val_status == GpsValidationStatus.ACCEPTED:
        cache_updated = update_latest_gps_cache(record)
        arrival_evs, passed_evs, completion_ev, reconciled_changed = (
            reconcile_trip_stops_from_gps_history(db, trip=trip, now=now)
        )
        freshness, age_sec = compute_freshness(record.recorded_at, now)

        # Only publish live GPS marker update if this observation is the newest verified point
        if cache_updated:
            publish_trip_event(
                trip.id,
                "gps_update",
                {
                    "bus_id": str(record.bus_id),
                    "trip_id": str(record.trip_id),
                    "latitude": record.latitude,
                    "longitude": record.longitude,
                    "speed_kmh": record.speed_kmh,
                    "recorded_at": record.recorded_at.isoformat(),
                    "received_at": record.received_at.isoformat(),
                    "sequence_number": record.sequence_number,
                    "freshness": freshness.value,
                    "age_seconds": age_sec,
                },
            )

        if completion_ev is not None:
            publish_trip_event(
                trip.id,
                "trip_status",
                {
                    "trip_id": str(trip.id),
                    "status": TripStatus.COMPLETED.value,
                    "timestamp": now.isoformat(),
                },
            )
        elif trip.status == TripStatus.ACTIVE and (cache_updated or reconciled_changed):
            preds = compute_and_store_trip_etas(
                db,
                trip=trip,
                now=now,
                source_gps=record if cache_updated else None,
                persist_rows=True,
                force_recompute=reconciled_changed,
            )
            record_delay_events_from_etas(db, trip=trip, predictions=preds, now=now)
            if preds and freshness == GpsFreshness.LIVE:
                waypoints, cum_m, _, stop_dist_m = _route_geometry_and_stop_distances(
                    db, trip
                )
                if waypoints:
                    _, bus_prog_m, _ = project_gps_onto_route(
                        record.latitude, record.longitude, waypoints, cum_m
                    )
                    evaluate_preparation_notifications(
                        db,
                        trip=trip,
                        predictions=preds,
                        latest_gps=record,
                        bus_progress_m=bus_prog_m,
                        stop_dist_m=stop_dist_m,
                        now=now,
                    )
            if preds:
                publish_trip_event(
                    trip.id,
                    "eta_update",
                    {
                        "trip_id": str(trip.id),
                        "freshness": freshness.value,
                        "server_time": now.isoformat(),
                        "state_revision": preds[0].state_revision,
                        "predictions": [p.model_dump(mode="json") for p in preds],
                    },
                )

    return GpsIngestResponse(
        status=val_status.value,
        record_id=record.id,
        validation_status=val_status,
        rejection_reason=reason,
        cache_updated=cache_updated,
    )
