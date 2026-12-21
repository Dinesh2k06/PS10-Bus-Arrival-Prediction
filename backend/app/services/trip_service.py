import uuid
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from app.core.audit import record_access_log
from app.models import Schedule, ScheduleStop, Trip, TripStatus, TripStop
from app.services.gps_cache import invalidate_trip_gps_cache, publish_trip_event

VALID_TRANSITIONS: dict[TripStatus, set[TripStatus]] = {
    TripStatus.SCHEDULED: {TripStatus.ACTIVE, TripStatus.CANCELLED},
    TripStatus.ACTIVE: {TripStatus.COMPLETED, TripStatus.CANCELLED},
    TripStatus.COMPLETED: set(),
    TripStatus.CANCELLED: set(),
}


def create_trip_from_schedule(
    db: Session,
    *,
    school_id: uuid.UUID,
    schedule_id: uuid.UUID,
    service_date: date,
    actor_user_id: uuid.UUID | None,
    request_id: str,
    auto_start: bool = False,
    simulation_mode: str = "REAL_TIME",
) -> Trip:
    """Create a trip from a schedule and snapshot scheduled arrivals into trip_stops."""
    schedule = db.scalar(
        select(Schedule)
        .where(Schedule.id == schedule_id, Schedule.school_id == school_id)
        .options(
            joinedload(Schedule.schedule_stops).joinedload(ScheduleStop.stop),
            joinedload(Schedule.bus),
        )
    )
    if schedule is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Schedule not found"
        )

    if auto_start:
        existing_active = db.scalar(
            select(Trip).where(
                Trip.bus_id == schedule.bus_id,
                Trip.status == TripStatus.ACTIVE,
            )
        )
        if existing_active is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Bus already has an active trip",
            )

    now = datetime.now(timezone.utc)
    local_tz = ZoneInfo("Asia/Kolkata")
    orig_dep_dt = datetime.combine(
        service_date, schedule.departure_time, tzinfo=local_tz
    ).astimezone(timezone.utc)
    effective_dep_dt = now if simulation_mode == "DEMONSTRATION" else orig_dep_dt
    schedule_shift = (now - orig_dep_dt) if simulation_mode == "DEMONSTRATION" else timedelta(0)

    initial_status = TripStatus.ACTIVE if auto_start else TripStatus.SCHEDULED
    trip = Trip(
        school_id=school_id,
        bus_id=schedule.bus_id,
        schedule_id=schedule.id,
        service_date=service_date,
        status=initial_status,
        simulation_mode=simulation_mode,
        effective_departure_at=effective_dep_dt,
        started_at=now if auto_start else None,
    )
    db.add(trip)

    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Bus already has an active trip",
        )

    for ss in sorted(schedule.schedule_stops, key=lambda s: s.stop_sequence):
        stop_date = (
            service_date + timedelta(days=1)
            if ss.planned_arrival_time < schedule.departure_time
            else service_date
        )
        orig_stop_dt = datetime.combine(
            stop_date, ss.planned_arrival_time, tzinfo=local_tz
        ).astimezone(timezone.utc)
        scheduled_dt = orig_stop_dt + schedule_shift
        db.add(
            TripStop(
                trip_id=trip.id,
                stop_id=ss.stop_id,
                stop_sequence=ss.stop_sequence,
                scheduled_arrival_at=scheduled_dt,
            )
        )

    record_access_log(
        db,
        school_id=school_id,
        actor_user_id=actor_user_id,
        action="CREATE_TRIP",
        resource_type="trip",
        resource_id=str(trip.id),
        request_id=request_id,
        outcome="SUCCESS",
    )
    db.commit()
    db.refresh(trip)
    if auto_start:
        from app.services.journey_notifications import record_trip_started_event

        record_trip_started_event(db, trip=trip, now=now)
    return trip


def transition_trip_status(
    db: Session,
    *,
    trip: Trip,
    new_status: TripStatus,
    actor_user_id: uuid.UUID | None,
    request_id: str,
) -> Trip:
    """Apply a validated state transition on a trip and broadcast lifecycle changes."""
    allowed = VALID_TRANSITIONS.get(trip.status, set())
    if new_status not in allowed:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Invalid trip transition from {trip.status.value} to {new_status.value}",
        )

    now = datetime.now(timezone.utc)
    if new_status == TripStatus.ACTIVE:
        existing_active = db.scalar(
            select(Trip).where(
                Trip.bus_id == trip.bus_id,
                Trip.status == TripStatus.ACTIVE,
                Trip.id != trip.id,
            )
        )
        if existing_active is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Bus already has an active trip",
            )
        trip.started_at = now
    elif new_status in (TripStatus.COMPLETED, TripStatus.CANCELLED):
        trip.completed_at = now

    trip.status = new_status
    record_access_log(
        db,
        school_id=trip.school_id,
        actor_user_id=actor_user_id,
        action=f"TRIP_{new_status.value}",
        resource_type="trip",
        resource_id=str(trip.id),
        request_id=request_id,
        outcome="SUCCESS",
    )

    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Bus already has an active trip",
        )

    db.refresh(trip)
    if new_status == TripStatus.ACTIVE:
        from app.services.journey_notifications import record_trip_started_event

        record_trip_started_event(db, trip=trip, now=now)
    if new_status in (TripStatus.COMPLETED, TripStatus.CANCELLED):
        invalidate_trip_gps_cache(trip.id)

    publish_trip_event(
        trip.id,
        "trip_status",
        {"trip_id": str(trip.id), "status": trip.status.value},
    )
    return trip
