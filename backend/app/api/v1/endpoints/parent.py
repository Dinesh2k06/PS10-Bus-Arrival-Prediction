import asyncio
import json
import uuid
from datetime import datetime, timezone

import redis.asyncio as aioredis
from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.api.deps import (
    get_authorised_student,
    get_authorised_trip,
    get_request_id,
    require_parent,
    verify_csrf,
)
from app.core.audit import record_access_log
from app.core.config import settings
from app.core.database import SessionLocal, get_db
from app.models import (
    DeletionRequest,
    ParentStudentLink,
    Route,
    Schedule,
    ShiftType,
    StudentAssignment,
    Trip,
    TripStatus,
    TripStop,
    User,
    UserSession,
)
from app.schemas.gps import LatestGpsSnapshot
from app.schemas.portal import (
    ActiveTripOut,
    DeletionRequestCreate,
    DeletionRequestOut,
    GeoPointOut,
    ParentAssignmentOut,
    ParentChildOut,
    ParentTripContextOut,
    TripStopContextOut,
)
from app.services.geo import compute_freshness
from app.services.gps_cache import get_latest_gps_with_fallback, trip_stream_channel

router = APIRouter(prefix="/parent", tags=["parent"])


@router.get("/children", response_model=list[ParentChildOut], summary="List authorised children")
def list_children(
    current_user: User = Depends(require_parent),
    db: Session = Depends(get_db),
) -> list[ParentChildOut]:
    links = db.scalars(
        select(ParentStudentLink)
        .where(
            ParentStudentLink.parent_user_id == current_user.id,
            ParentStudentLink.school_id == current_user.school_id,
        )
        .options(joinedload(ParentStudentLink.student))
    ).all()
    return [
        ParentChildOut(
            id=link.student.id,
            student_code=link.student.student_code,
            display_name=link.student.display_name,
            grade_label=link.student.grade_label,
            relationship_type=link.relationship_type,
        )
        for link in links
    ]


@router.get(
    "/children/{student_id}",
    response_model=ParentChildOut,
    summary="Get details for one authorised child",
)
def get_child_detail(
    student_id: uuid.UUID,
    current_user: User = Depends(require_parent),
    db: Session = Depends(get_db),
    request_id: str = Depends(get_request_id),
) -> ParentChildOut:
    student = get_authorised_student(student_id, current_user, db, request_id)
    link = db.scalar(
        select(ParentStudentLink).where(
            ParentStudentLink.parent_user_id == current_user.id,
            ParentStudentLink.student_id == student.id,
        )
    )
    return ParentChildOut(
        id=student.id,
        student_code=student.student_code,
        display_name=student.display_name,
        grade_label=student.grade_label,
        relationship_type=link.relationship_type if link else "GUARDIAN",
    )


@router.get(
    "/assignments",
    response_model=list[ParentAssignmentOut],
    summary="List transport assignments for authorised children",
)
def list_parent_assignments(
    current_user: User = Depends(require_parent),
    db: Session = Depends(get_db),
) -> list[ParentAssignmentOut]:
    rows = (
        db.scalars(
            select(StudentAssignment)
            .join(
                ParentStudentLink,
                ParentStudentLink.student_id == StudentAssignment.student_id,
            )
            .where(
                ParentStudentLink.parent_user_id == current_user.id,
                StudentAssignment.school_id == current_user.school_id,
                StudentAssignment.is_active.is_(True),
            )
            .options(
                joinedload(StudentAssignment.student),
                joinedload(StudentAssignment.schedule).joinedload(Schedule.bus),
                joinedload(StudentAssignment.schedule).joinedload(Schedule.route),
                joinedload(StudentAssignment.schedule).joinedload(Schedule.schedule_stops),
                joinedload(StudentAssignment.stop),
            )
        )
        .unique()
        .all()
    )

    result: list[ParentAssignmentOut] = []
    for row in rows:
        planned = next(
            (
                ss.planned_arrival_time
                for ss in row.schedule.schedule_stops
                if ss.stop_id == row.stop_id
            ),
            None,
        )
        result.append(
            ParentAssignmentOut(
                assignment_id=row.id,
                student_id=row.student_id,
                student_name=row.student.display_name,
                schedule_id=row.schedule_id,
                schedule_code=row.schedule.schedule_code,
                shift=row.schedule.shift,
                departure_time=row.schedule.departure_time,
                bus_code=row.schedule.bus.bus_code,
                route_code=row.schedule.route.route_code,
                route_name=row.schedule.route.name,
                stop_code=row.stop.stop_code,
                stop_name=row.stop.name,
                planned_arrival_time=planned,
            )
        )
    return result


@router.get(
    "/trips/active",
    response_model=list[ActiveTripOut],
    summary="List active trips authorised for the parent's children",
)
def list_active_trips(
    current_user: User = Depends(require_parent),
    db: Session = Depends(get_db),
) -> list[ActiveTripOut]:
    trips = (
        db.scalars(
            select(Trip)
            .join(StudentAssignment, StudentAssignment.schedule_id == Trip.schedule_id)
            .join(
                ParentStudentLink,
                ParentStudentLink.student_id == StudentAssignment.student_id,
            )
            .where(
                ParentStudentLink.parent_user_id == current_user.id,
                Trip.school_id == current_user.school_id,
                Trip.status == TripStatus.ACTIVE,
                StudentAssignment.is_active.is_(True),
            )
        )
        .unique()
        .all()
    )
    return [ActiveTripOut.model_validate(t) for t in trips]


@router.get(
    "/trips/{trip_id}",
    response_model=ActiveTripOut,
    summary="Get one authorised trip",
)
def get_trip_detail(
    trip_id: uuid.UUID,
    current_user: User = Depends(require_parent),
    db: Session = Depends(get_db),
    request_id: str = Depends(get_request_id),
) -> ActiveTripOut:
    trip = get_authorised_trip(trip_id, current_user, db, request_id)
    return ActiveTripOut.model_validate(trip)


def _build_snapshot_dict(trip_id: uuid.UUID, db: Session) -> dict | None:
    raw = get_latest_gps_with_fallback(trip_id, db)
    if raw is None:
        return None
    rec_dt = datetime.fromisoformat(raw["recorded_at"])
    freshness, age_sec = compute_freshness(rec_dt)
    return {
        "bus_id": raw["bus_id"],
        "trip_id": raw["trip_id"],
        "latitude": raw["latitude"],
        "longitude": raw["longitude"],
        "speed_kmh": raw["speed_kmh"],
        "recorded_at": raw["recorded_at"],
        "received_at": raw["received_at"],
        "sequence_number": raw["sequence_number"],
        "freshness": freshness.value,
        "age_seconds": age_sec,
        "eta_text": "Prediction not available yet.",
    }


@router.get(
    "/trips/{trip_id}/context",
    response_model=ParentTripContextOut,
    summary="Get route geometry, stops, and latest verified GPS for an authorised trip",
)
def get_trip_context(
    trip_id: uuid.UUID,
    current_user: User = Depends(require_parent),
    db: Session = Depends(get_db),
    request_id: str = Depends(get_request_id),
) -> ParentTripContextOut:
    trip = get_authorised_trip(trip_id, current_user, db, request_id)
    schedule = db.scalar(
        select(Schedule)
        .where(Schedule.id == trip.schedule_id)
        .options(
            joinedload(Schedule.bus),
            joinedload(Schedule.route).joinedload(Route.geometry_points),
        )
    )
    if schedule is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Schedule not found")

    assigned_stop_ids = set(
        db.scalars(
            select(StudentAssignment.stop_id)
            .join(
                ParentStudentLink,
                ParentStudentLink.student_id == StudentAssignment.student_id,
            )
            .where(
                ParentStudentLink.parent_user_id == current_user.id,
                StudentAssignment.schedule_id == trip.schedule_id,
                StudentAssignment.is_active.is_(True),
            )
        ).all()
    )

    geom_pts = sorted(schedule.route.geometry_points, key=lambda g: g.point_sequence)
    if schedule.shift == ShiftType.EVENING:
        geom_pts = list(reversed(geom_pts))

    trip_stops = db.scalars(
        select(TripStop)
        .where(TripStop.trip_id == trip.id)
        .order_by(TripStop.stop_sequence)
    ).all()
    from app.models import Stop

    stop_map = {
        s.id: s
        for s in db.scalars(
            select(Stop).where(Stop.id.in_([ts.stop_id for ts in trip_stops]))
        ).all()
    }

    stops_out = [
        TripStopContextOut(
            stop_id=ts.stop_id,
            stop_code=stop_map[ts.stop_id].stop_code,
            stop_name=stop_map[ts.stop_id].name,
            stop_sequence=ts.stop_sequence,
            latitude=stop_map[ts.stop_id].latitude,
            longitude=stop_map[ts.stop_id].longitude,
            scheduled_arrival_at=ts.scheduled_arrival_at,
            is_assigned_stop=ts.stop_id in assigned_stop_ids,
        )
        for ts in trip_stops
        if ts.stop_id in stop_map
    ]

    snap = _build_snapshot_dict(trip.id, db)
    latest_gps = LatestGpsSnapshot(**snap) if snap is not None else None

    return ParentTripContextOut(
        trip_id=trip.id,
        bus_id=trip.bus_id,
        bus_code=schedule.bus.bus_code,
        route_code=schedule.route.route_code,
        route_name=schedule.route.name,
        shift=schedule.shift,
        status=trip.status,
        geometry=[GeoPointOut(latitude=g.latitude, longitude=g.longitude) for g in geom_pts],
        stops=stops_out,
        latest_gps=latest_gps,
    )


def _format_sse(event_name: str, data: dict) -> str:
    return f"event: {event_name}\ndata: {json.dumps(data)}\n\n"


def _check_stream_still_authorised(
    user_id: uuid.UUID,
    session_id: uuid.UUID,
    trip_id: uuid.UUID,
    school_id: uuid.UUID,
) -> tuple[bool, str | None, dict | None]:
    """Revalidate session, parent assignment, and active trip status."""
    if SessionLocal is None:
        return False, "database_unavailable", None
    with SessionLocal() as db:
        now = datetime.now(timezone.utc)
        session = db.scalar(
            select(UserSession).where(
                UserSession.id == session_id, UserSession.user_id == user_id
            )
        )
        if session is None or session.revoked_at is not None or session.expires_at <= now:
            return False, "session_revoked", None

        user = db.scalar(select(User).where(User.id == user_id))
        if user is None or not user.is_active:
            return False, "user_inactive", None

        trip = db.scalar(
            select(Trip).where(Trip.id == trip_id, Trip.school_id == school_id)
        )
        if trip is None or trip.status != TripStatus.ACTIVE:
            return False, "trip_inactive", None

        assignment = db.scalar(
            select(StudentAssignment)
            .join(
                ParentStudentLink,
                ParentStudentLink.student_id == StudentAssignment.student_id,
            )
            .where(
                ParentStudentLink.parent_user_id == user_id,
                StudentAssignment.schedule_id == trip.schedule_id,
                StudentAssignment.school_id == school_id,
                StudentAssignment.is_active.is_(True),
            )
        )
        if assignment is None:
            return False, "access_revoked", None

        snap = _build_snapshot_dict(trip_id, db)
        return True, None, snap


@router.get(
    "/trips/{trip_id}/stream",
    summary="Server-Sent Events stream for an authorised active trip",
)
async def stream_trip_updates(
    trip_id: uuid.UUID,
    request: Request,
    current_user: User = Depends(require_parent),
    db: Session = Depends(get_db),
    request_id: str = Depends(get_request_id),
) -> StreamingResponse:
    trip = get_authorised_trip(trip_id, current_user, db, request_id)
    if trip.status != TripStatus.ACTIVE:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Trip is not active",
        )

    session_id: uuid.UUID = request.state.session_id
    user_id = current_user.id
    school_id = current_user.school_id
    initial_snap = _build_snapshot_dict(trip_id, db)

    async def event_generator():
        yield _format_sse(
            "snapshot",
            {
                "trip_id": str(trip_id),
                "status": TripStatus.ACTIVE.value,
                "latest_gps": initial_snap,
            },
        )

        redis_client = aioredis.from_url(
            settings.redis_connection_url, decode_responses=True
        )
        pubsub = redis_client.pubsub()
        channel = trip_stream_channel(trip_id)
        await pubsub.subscribe(channel)

        last_heartbeat = asyncio.get_event_loop().time()
        last_recheck = last_heartbeat

        try:
            while True:
                if await request.is_disconnected():
                    break

                msg = await pubsub.get_message(
                    ignore_subscribe_messages=True, timeout=1.0
                )
                if msg and msg.get("type") == "message":
                    try:
                        parsed = json.loads(msg["data"])
                        ev_name = parsed.get("event", "gps_update")
                        ev_data = parsed.get("data", {})
                        yield _format_sse(ev_name, ev_data)
                        if ev_name == "trip_status" and ev_data.get("status") != "ACTIVE":
                            yield _format_sse(
                                "stream_closed", {"reason": "trip_ended"}
                            )
                            break
                    except json.JSONDecodeError:
                        pass

                now_mono = asyncio.get_event_loop().time()
                if now_mono - last_recheck >= 5.0:
                    last_recheck = now_mono
                    ok, reason, snap = await asyncio.to_thread(
                        _check_stream_still_authorised,
                        user_id,
                        session_id,
                        trip_id,
                        school_id,
                    )
                    if not ok:
                        yield _format_sse("stream_closed", {"reason": reason})
                        break
                    # Emit freshness update even when no new GPS arrived
                    yield _format_sse(
                        "freshness_update",
                        {
                            "trip_id": str(trip_id),
                            "freshness": snap["freshness"] if snap else "UNAVAILABLE",
                            "age_seconds": snap["age_seconds"] if snap else None,
                        },
                    )

                if now_mono - last_heartbeat >= 15.0:
                    last_heartbeat = now_mono
                    yield _format_sse(
                        "heartbeat",
                        {"ts": datetime.now(timezone.utc).isoformat()},
                    )
        finally:
            await pubsub.unsubscribe(channel)
            await pubsub.close()
            await redis_client.close()

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.post(
    "/deletion-requests",
    response_model=DeletionRequestOut,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(verify_csrf)],
    summary="Submit a personal data deletion request",
)
def create_deletion_request(
    payload: DeletionRequestCreate,
    current_user: User = Depends(require_parent),
    db: Session = Depends(get_db),
    request_id: str = Depends(get_request_id),
) -> DeletionRequestOut:
    req = DeletionRequest(
        school_id=current_user.school_id,
        parent_user_id=current_user.id,
        reason=payload.reason,
    )
    db.add(req)
    db.flush()

    record_access_log(
        db,
        school_id=current_user.school_id,
        actor_user_id=current_user.id,
        action="CREATE_DELETION_REQUEST",
        resource_type="deletion_request",
        resource_id=str(req.id),
        request_id=request_id,
        outcome="SUCCESS",
    )
    db.commit()
    db.refresh(req)
    return DeletionRequestOut.model_validate(req)


@router.get(
    "/deletion-requests",
    response_model=list[DeletionRequestOut],
    summary="List own deletion requests",
)
def list_own_deletion_requests(
    current_user: User = Depends(require_parent),
    db: Session = Depends(get_db),
) -> list[DeletionRequestOut]:
    rows = db.scalars(
        select(DeletionRequest)
        .where(
            DeletionRequest.school_id == current_user.school_id,
            DeletionRequest.parent_user_id == current_user.id,
        )
        .order_by(DeletionRequest.created_at.desc())
    ).all()
    return [DeletionRequestOut.model_validate(r) for r in rows]
