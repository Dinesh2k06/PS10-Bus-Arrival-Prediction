"""Transactional event creation, geofence arrival, completion, and outbox delivery."""

from __future__ import annotations

import logging
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session, joinedload

from app.core.config import settings
from app.models import (
    EventOutbox,
    GpsRecord,
    GpsValidationStatus,
    Notification,
    ParentStudentLink,
    Schedule,
    Stop,
    Student,
    StudentAssignment,
    Trip,
    TripEvent,
    TripStatus,
    TripStop,
)
from app.schemas.eta import StopEtaPrediction
from app.services.eta_service import invalidate_eta_cache
from app.services.geo import haversine_km
from app.services.gps_cache import invalidate_trip_gps_cache, publish_trip_event
from app.services.trip_service import transition_trip_status

logger = logging.getLogger(__name__)
RETRY_DELAYS_SEC = (5, 15, 30)


def _create_event_with_outbox(
    db: Session,
    *,
    logical_event_id: str,
    school_id: uuid.UUID,
    trip_id: uuid.UUID,
    stop_id: uuid.UUID | None,
    event_type: str,
    event_timestamp: datetime,
    payload: dict[str, Any],
) -> TripEvent | None:
    """Insert a deduplicated TripEvent + EventOutbox in the same transaction."""
    stmt = (
        pg_insert(TripEvent)
        .values(
            id=uuid.uuid4(),
            logical_event_id=logical_event_id,
            school_id=school_id,
            trip_id=trip_id,
            stop_id=stop_id,
            event_type=event_type,
            event_timestamp=event_timestamp,
            payload=payload,
        )
        .on_conflict_do_nothing(constraint="uq_events_logical_id")
        .returning(TripEvent.id)
    )
    inserted_id = db.execute(stmt).scalar_one_or_none()
    if inserted_id is None:
        return None

    db.add(
        EventOutbox(
            id=uuid.uuid4(),
            event_id=inserted_id,
            school_id=school_id,
            delivery_status="PENDING",
            attempt_count=0,
            next_attempt_at=event_timestamp,
        )
    )
    db.flush()
    return db.scalar(select(TripEvent).where(TripEvent.id == inserted_id))


def record_delay_events_from_etas(
    db: Session,
    *,
    trip: Trip,
    predictions: list[StopEtaPrediction],
    now: datetime | None = None,
) -> list[TripEvent]:
    """Create deduplicated DELAY events when predicted delay > 300s."""
    created: list[TripEvent] = []
    ts = now or datetime.now(timezone.utc)
    for pred in predictions:
        if pred.arrived or not pred.delay_flag or pred.delay_minutes is None:
            continue
        if pred.prediction_method == "UNAVAILABLE":
            continue
        logical_id = f"{trip.id}-{pred.stop_id}-DELAY"
        ev = _create_event_with_outbox(
            db,
            logical_event_id=logical_id,
            school_id=trip.school_id,
            trip_id=trip.id,
            stop_id=pred.stop_id,
            event_type="DELAY",
            event_timestamp=ts,
            payload={
                "delay_minutes": round(pred.delay_minutes, 1),
                "is_estimate": pred.is_estimate,
                "prediction_method": pred.prediction_method,
                "stop_name": pred.stop_name,
                "expected_arrival": (
                    pred.predicted_arrival.isoformat() if pred.predicted_arrival else None
                ),
            },
        )
        if ev is not None:
            pred.event_id = ev.id
            created.append(ev)
    if created:
        db.commit()
    return created


def evaluate_verified_arrival_and_completion(
    db: Session,
    *,
    trip: Trip,
    latest_gps: GpsRecord,
    is_live_fresh: bool,
) -> tuple[TripEvent | None, TripEvent | None]:
    """Verify stop arrival using fresh GPS, 50m geofence, <=5 km/h, and 2 consecutive observations.

    Automatically completes the trip when the final destination stop is verified.
    """
    if not is_live_fresh:
        return None, None
    if latest_gps.validation_status != GpsValidationStatus.ACCEPTED:
        return None, None

    unreached_stops = db.scalars(
        select(TripStop)
        .where(TripStop.trip_id == trip.id, TripStop.actual_arrival_at.is_(None))
        .order_by(TripStop.stop_sequence.asc())
    ).all()
    if not unreached_stops:
        return None, None

    # Fetch 2 most recent ACCEPTED GPS observations in sequence order
    last_two = db.scalars(
        select(GpsRecord)
        .where(
            GpsRecord.trip_id == trip.id,
            GpsRecord.validation_status == GpsValidationStatus.ACCEPTED,
        )
        .order_by(GpsRecord.sequence_number.desc())
        .limit(2)
    ).all()
    if len(last_two) < 2:
        return None, None

    target_ts = unreached_stops[0]
    stop = db.scalar(select(Stop).where(Stop.id == target_ts.stop_id))
    if stop is None:
        return None, None

    qualifies = True
    for rec in last_two:
        dist_m = (
            haversine_km(rec.latitude, rec.longitude, stop.latitude, stop.longitude)
            * 1000.0
        )
        if (
            dist_m > settings.GPS_ARRIVAL_GEOFENCE_METERS
            or rec.speed_kmh > settings.GPS_ARRIVAL_MAX_SPEED_KMH
        ):
            qualifies = False
            break

    if not qualifies:
        return None, None

    obs_ts = latest_gps.recorded_at
    if obs_ts.tzinfo is None:
        obs_ts = obs_ts.replace(tzinfo=timezone.utc)

    target_ts.actual_arrival_at = obs_ts
    arrival_ev = _create_event_with_outbox(
        db,
        logical_event_id=f"{trip.id}-{stop.id}-ARRIVAL",
        school_id=trip.school_id,
        trip_id=trip.id,
        stop_id=stop.id,
        event_type="ARRIVAL",
        event_timestamp=obs_ts,
        payload={
            "stop_name": stop.name,
            "stop_sequence": target_ts.stop_sequence,
        },
    )

    completion_ev: TripEvent | None = None
    remaining_after = [s for s in unreached_stops[1:] if s.actual_arrival_at is None]
    if not remaining_after and trip.status == TripStatus.ACTIVE:
        transition_trip_status(
            db,
            trip=trip,
            new_status=TripStatus.COMPLETED,
            actor_user_id=None,
            request_id=f"verified-complete-{trip.id}",
        )
        completion_ev = _create_event_with_outbox(
            db,
            logical_event_id=f"{trip.id}-COMPLETION",
            school_id=trip.school_id,
            trip_id=trip.id,
            stop_id=stop.id,
            event_type="COMPLETION",
            event_timestamp=obs_ts,
            payload={"destination_stop": stop.name},
        )
        invalidate_trip_gps_cache(trip.id)
        invalidate_eta_cache(trip.id)

    db.commit()
    return arrival_ev, completion_ev


IST = ZoneInfo("Asia/Kolkata")


def _build_parent_message_for_students(
    event: TripEvent,
    *,
    student_names: list[str],
    bus_code: str,
    direction: str,
    stop_name: str | None,
    expected_arrival: datetime | None,
    delay_minutes: float | None,
) -> str:
    payload = event.payload or {}
    students_label = ", ".join(student_names) if student_names else "Authorized student"
    dir_label = "Morning pickup" if direction == "MORNING" else "Evening drop-off"
    stop_label = stop_name or payload.get("stop_name") or "assigned stop"
    eta_str = (
        f" Expected arrival: {expected_arrival.astimezone(IST).strftime('%I:%M %p')}."
        if expected_arrival is not None
        else ""
    )

    if event.event_type == "TRIP_STARTED":
        if direction == "EVENING":
            return (
                f"Journey started – {students_label} ({bus_code}): "
                f"{students_label}'s evening bus journey has started from school."
            )
        return (
            f"Journey started – {students_label} ({bus_code}): "
            f"{students_label}'s bus {bus_code} has started its morning journey from the depot."
        )
    if event.event_type == "GET_READY":
        mins = max(1, int(round(float(payload.get("eta_minutes", 10)))))
        return (
            f"Get ready – {students_label} ({bus_code} | {dir_label}): "
            f"{students_label}'s bus is expected to arrive at {stop_label} in approximately {mins} minutes. Please get ready."
        )
    if event.event_type == "PROCEED_TO_STOP":
        mins = max(1, int(round(float(payload.get("eta_minutes", 5)))))
        stop_kind = "drop-off stop" if direction == "EVENING" else "pickup stop"
        return (
            f"Proceed to stop – {students_label} ({bus_code} | {dir_label}): "
            f"{students_label}'s bus is approximately {mins} minutes away. Please proceed safely to your assigned {stop_kind} ({stop_label})."
        )
    if event.event_type == "BUS_NEARBY":
        return (
            f"Bus nearby – {students_label} ({bus_code} | {dir_label}): "
            f"{bus_code} is approaching {students_label}'s assigned stop ({stop_label}). Please be ready."
        )
    if event.event_type == "SCHOOL_ARRIVAL":
        arr_ts_raw = payload.get("actual_arrival_at")
        arr_str = ""
        if arr_ts_raw:
            try:
                arr_dt = datetime.fromisoformat(str(arr_ts_raw).replace("Z", "+00:00"))
                arr_ist = arr_dt.astimezone(ZoneInfo("Asia/Kolkata")).strftime("%I:%M %p")
                arr_str = f" at {arr_ist}"
            except ValueError:
                pass
        return (
            f"School arrival – {students_label} ({bus_code}): "
            f"{bus_code} has arrived at school{arr_str}. {students_label}'s assigned morning bus journey is complete."
        )
    if event.event_type == "DELAY":
        mins = max(1, int(round(float(delay_minutes or payload.get("delay_minutes", 6)))))
        prefix = "Estimated: " if payload.get("is_estimate") else ""
        return (
            f"{dir_label} delay – {students_label} ({bus_code}): "
            f"{prefix}Your child's bus is estimated to arrive {mins} minutes late at {stop_label}.{eta_str}"
        )
    if event.event_type == "ARRIVAL":
        arr_ts_raw = payload.get("actual_arrival_at")
        arr_str = ""
        if arr_ts_raw:
            try:
                arr_dt = datetime.fromisoformat(str(arr_ts_raw).replace("Z", "+00:00"))
                arr_ist = arr_dt.astimezone(ZoneInfo("Asia/Kolkata")).strftime("%I:%M %p")
                arr_str = f" at {arr_ist}"
            except ValueError:
                pass
        return (
            f"Bus arrived – {students_label} ({bus_code} | {dir_label}): "
            f"Your child's bus arrived at {stop_label}{arr_str}."
        )
    if event.event_type == "STOP_PASSED_UNCONFIRMED":
        return (
            f"Stop passed (unconfirmed) – {students_label} ({bus_code} | {dir_label}): "
            f"Your child's bus has passed {stop_label}, but arrival could not be confirmed due to missing GPS evidence."
        )
    if event.event_type == "COMPLETION":
        dest = payload.get("destination_stop") or "its final scheduled stop"
        return (
            f"Route completed – {students_label} ({bus_code} | {dir_label}): "
            f"The {dir_label} bus route has reached {dest}."
        )
    return f"School bus update – {students_label} ({bus_code})."


def _authorised_parent_students_for_event(
    db: Session, trip: Trip, event: TripEvent
) -> dict[uuid.UUID, list[Student]]:
    stmt = (
        select(ParentStudentLink.parent_user_id, Student)
        .join(
            StudentAssignment,
            StudentAssignment.student_id == ParentStudentLink.student_id,
        )
        .join(Student, Student.id == ParentStudentLink.student_id)
        .where(
            StudentAssignment.schedule_id == trip.schedule_id,
            StudentAssignment.school_id == trip.school_id,
            StudentAssignment.is_active.is_(True),
            ParentStudentLink.school_id == trip.school_id,
        )
        .order_by(Student.student_code.asc())
    )
    if (
        event.event_type
        in (
            "DELAY",
            "ARRIVAL",
            "STOP_PASSED_UNCONFIRMED",
            "GET_READY",
            "PROCEED_TO_STOP",
            "BUS_NEARBY",
        )
        and event.stop_id is not None
    ):
        stmt = stmt.where(StudentAssignment.stop_id == event.stop_id)

    grouped: dict[uuid.UUID, list[Student]] = {}
    seen: dict[uuid.UUID, set[uuid.UUID]] = {}
    for pid, stu in db.execute(stmt).all():
        bucket = grouped.setdefault(pid, [])
        seen_ids = seen.setdefault(pid, set())
        if stu.id not in seen_ids:
            seen_ids.add(stu.id)
            bucket.append(stu)
    return grouped


def process_outbox_batch(
    db: Session, *, batch_size: int = 25, now: datetime | None = None
) -> dict[str, int]:
    """Claim pending outbox entries with FOR UPDATE SKIP LOCKED and deliver notifications."""
    cur_now = now or datetime.now(timezone.utc)
    entries = db.scalars(
        select(EventOutbox)
        .where(
            EventOutbox.delivery_status == "PENDING",
            EventOutbox.next_attempt_at <= cur_now,
        )
        .order_by(EventOutbox.next_attempt_at.asc())
        .limit(batch_size)
        .with_for_update(skip_locked=True)
    ).all()

    delivered = 0
    retried = 0
    failed = 0

    for entry in entries:
        try:
            event = db.scalar(select(TripEvent).where(TripEvent.id == entry.event_id))
            if event is None:
                entry.delivery_status = "FAILED"
                entry.last_error = "Missing TripEvent reference"
                entry.processed_at = cur_now
                failed += 1
                continue

            trip = db.scalar(select(Trip).where(Trip.id == event.trip_id))
            if trip is None:
                entry.delivery_status = "FAILED"
                entry.last_error = "Missing Trip reference"
                entry.processed_at = cur_now
                failed += 1
                continue

            schedule = db.scalar(
                select(Schedule)
                .where(Schedule.id == trip.schedule_id)
                .options(joinedload(Schedule.bus))
            )
            bus_code = schedule.bus.bus_code if schedule and schedule.bus else "BUS"
            direction = schedule.shift.value if schedule else "MORNING"
            payload = event.payload or {}
            stop_name = payload.get("stop_name")
            if not stop_name and event.stop_id is not None:
                stop_obj = db.scalar(select(Stop).where(Stop.id == event.stop_id))
                stop_name = stop_obj.name if stop_obj else None

            exp_arr: datetime | None = None
            if payload.get("expected_arrival"):
                try:
                    exp_arr = datetime.fromisoformat(
                        str(payload["expected_arrival"]).replace("Z", "+00:00")
                    )
                except ValueError:
                    exp_arr = None
            delay_min = (
                float(payload["delay_minutes"])
                if payload.get("delay_minutes") is not None
                else None
            )

            parent_students = _authorised_parent_students_for_event(db, trip, event)

            for pid, students_list in parent_students.items():
                stu_ids = [str(s.id) for s in students_list]
                stu_names = [s.display_name for s in students_list]
                msg = _build_parent_message_for_students(
                    event,
                    student_names=stu_names,
                    bus_code=bus_code,
                    direction=direction,
                    stop_name=stop_name,
                    expected_arrival=exp_arr,
                    delay_minutes=delay_min,
                )
                ins = (
                    pg_insert(Notification)
                    .values(
                        id=uuid.uuid4(),
                        event_id=event.id,
                        recipient_user_id=pid,
                        school_id=event.school_id,
                        trip_id=event.trip_id,
                        stop_id=event.stop_id,
                        notification_type=event.event_type,
                        message=msg,
                        student_ids=stu_ids,
                        student_names=stu_names,
                        bus_code=bus_code,
                        direction=direction,
                        stop_name=stop_name,
                        expected_arrival=exp_arr,
                        delay_minutes=delay_min,
                        delivery_status="DELIVERED",
                    )
                    .on_conflict_do_nothing(
                        constraint="uq_notifications_event_recipient"
                    )
                )
                db.execute(ins)

            entry.delivery_status = "DELIVERED"
            entry.processed_at = cur_now
            entry.last_error = None
            delivered += 1

            publish_trip_event(
                event.trip_id,
                "notification_update",
                {
                    "event_id": str(event.id),
                    "trip_id": str(event.trip_id),
                    "stop_id": str(event.stop_id) if event.stop_id else None,
                    "notification_type": event.event_type,
                    "timestamp": cur_now.isoformat(),
                },
            )
        except Exception as exc:
            entry.attempt_count += 1
            entry.last_error = str(exc)[:490]
            if entry.attempt_count >= len(RETRY_DELAYS_SEC):
                entry.delivery_status = "FAILED"
                entry.processed_at = cur_now
                failed += 1
            else:
                delay_sec = RETRY_DELAYS_SEC[entry.attempt_count - 1]
                entry.next_attempt_at = cur_now + timedelta(seconds=delay_sec)
                retried += 1

    db.commit()
    return {"claimed": len(entries), "delivered": delivered, "retried": retried, "failed": failed}
