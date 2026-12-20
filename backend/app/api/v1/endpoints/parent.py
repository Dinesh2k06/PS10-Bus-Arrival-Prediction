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
    Notification,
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
from app.schemas.eta import (
    NotificationListResponse,
    NotificationOut,
    StopEtaPrediction,
    UnreadCountResponse,
)
from app.schemas.journey import (
    AssistantQuickIntent,
    QuickQuestionAnswerOut,
    SmartJourneyResponse,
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
from app.services.assistant_service import answer_quick_question
from app.services.eta_service import compute_and_store_trip_etas, get_cached_trip_etas
from app.services.geo import compute_freshness
from app.services.gps_cache import get_latest_gps_with_fallback, trip_stream_channel
from app.services.journey_service import build_smart_journey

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

    cached_etas = get_cached_trip_etas(trip.id)
    if cached_etas is not None:
        all_etas = [StopEtaPrediction(**c) for c in cached_etas]
    else:
        all_etas = compute_and_store_trip_etas(db, trip=trip, persist_rows=False)
    parent_etas = [e for e in all_etas if e.stop_id in assigned_stop_ids]

    return ParentTripContextOut(
        trip_id=trip.id,
        bus_id=trip.bus_id,
        bus_code=schedule.bus.bus_code,
        route_code=schedule.route.route_code,
        route_name=schedule.route.name,
        shift=schedule.shift,
        status=trip.status,
        simulation_mode=trip.simulation_mode,
        geometry=[GeoPointOut(latitude=g.latitude, longitude=g.longitude) for g in geom_pts],
        stops=stops_out,
        latest_gps=latest_gps,
        etas=parent_etas,
        server_time=datetime.now(timezone.utc),
    )


def _get_parent_assigned_stop_id(
    db: Session, *, parent_user_id: uuid.UUID, schedule_id: uuid.UUID
) -> uuid.UUID | None:
    return db.scalar(
        select(StudentAssignment.stop_id)
        .join(
            ParentStudentLink,
            ParentStudentLink.student_id == StudentAssignment.student_id,
        )
        .where(
            ParentStudentLink.parent_user_id == parent_user_id,
            StudentAssignment.schedule_id == schedule_id,
            StudentAssignment.is_active.is_(True),
        )
        .limit(1)
    )


@router.get(
    "/trips/{trip_id}/journey",
    response_model=SmartJourneyResponse,
    summary="Get Smart Journey linear state, landmarks, and assistant status",
)
def get_trip_journey(
    trip_id: uuid.UUID,
    current_user: User = Depends(require_parent),
    db: Session = Depends(get_db),
    request_id: str = Depends(get_request_id),
) -> SmartJourneyResponse:
    trip = get_authorised_trip(trip_id, current_user, db, request_id)
    assigned_stop_id = _get_parent_assigned_stop_id(
        db, parent_user_id=current_user.id, schedule_id=trip.schedule_id
    )
    return build_smart_journey(db, trip=trip, assigned_stop_id=assigned_stop_id)


@router.get(
    "/trips/{trip_id}/assistant/ask",
    response_model=QuickQuestionAnswerOut,
    summary="Ask a deterministic quick question about an authorised trip",
)
def ask_journey_assistant(
    trip_id: uuid.UUID,
    intent: AssistantQuickIntent,
    current_user: User = Depends(require_parent),
    db: Session = Depends(get_db),
    request_id: str = Depends(get_request_id),
) -> QuickQuestionAnswerOut:
    trip = get_authorised_trip(trip_id, current_user, db, request_id)
    assigned_stop_id = _get_parent_assigned_stop_id(
        db, parent_user_id=current_user.id, schedule_id=trip.schedule_id
    )
    state = build_smart_journey(db, trip=trip, assigned_stop_id=assigned_stop_id)
    return answer_quick_question(
        intent=intent,
        journey=state.journey,
        route_points=state.route_points,
        assistant=state.assistant,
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
    assigned_stop_ids = {
        str(sid)
        for sid in db.scalars(
            select(StudentAssignment.stop_id)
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
        ).all()
    }
    initial_snap = _build_snapshot_dict(trip_id, db)
    primary_stop_id = _get_parent_assigned_stop_id(
        db, parent_user_id=user_id, schedule_id=trip.schedule_id
    )
    initial_journey = build_smart_journey(
        db, trip=trip, assigned_stop_id=primary_stop_id
    ).model_dump(mode="json")
    cached_etas = get_cached_trip_etas(trip_id)
    if cached_etas is not None:
        initial_etas = [
            c for c in cached_etas if str(c.get("stop_id")) in assigned_stop_ids
        ]
    else:
        initial_etas = [
            p.model_dump(mode="json")
            for p in compute_and_store_trip_etas(db, trip=trip, persist_rows=False)
            if str(p.stop_id) in assigned_stop_ids
        ]
    recent_notifs = [
        NotificationOut(
            id=n.id,
            event_id=n.event_id,
            trip_id=n.trip_id,
            stop_id=n.stop_id,
            notification_type=n.notification_type,
            message=n.message,
            read_at=n.read_at,
            delivery_status=n.delivery_status,
            created_at=n.created_at,
        ).model_dump(mode="json")
        for n in db.scalars(
            select(Notification)
            .where(
                Notification.recipient_user_id == user_id,
                Notification.school_id == school_id,
                Notification.trip_id == trip_id,
            )
            .order_by(Notification.created_at.desc())
            .limit(10)
        ).all()
    ]

    async def event_generator():
        yield _format_sse(
            "snapshot",
            {
                "trip_id": str(trip_id),
                "status": TripStatus.ACTIVE.value,
                "latest_gps": initial_snap,
                "etas": initial_etas,
                "journey": initial_journey,
                "notifications": recent_notifs,
                "server_time": datetime.now(timezone.utc).isoformat(),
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
                        if ev_name == "eta_update":
                            preds = [
                                p
                                for p in ev_data.get("predictions", [])
                                if str(p.get("stop_id")) in assigned_stop_ids
                            ]
                            if not preds:
                                continue
                            ev_data = {**ev_data, "predictions": preds}
                        elif ev_name == "notification_update":
                            n_type = ev_data.get("notification_type")
                            n_stop = ev_data.get("stop_id")
                            if (
                                n_type != "COMPLETION"
                                and n_stop is not None
                                and str(n_stop) not in assigned_stop_ids
                            ):
                                continue
                        yield _format_sse(ev_name, ev_data)
                        if ev_name in ("gps_update", "eta_update", "freshness_update", "trip_status"):
                            def _compute_j():
                                if SessionLocal is None:
                                    return None
                                with SessionLocal() as jdb:
                                    jtrip = jdb.scalar(select(Trip).where(Trip.id == trip_id))
                                    if jtrip is None:
                                        return None
                                    return build_smart_journey(
                                        jdb, trip=jtrip, assigned_stop_id=primary_stop_id
                                    ).model_dump(mode="json")

                            j_payload = await asyncio.to_thread(_compute_j)
                            if j_payload is not None:
                                yield _format_sse("journey_update", j_payload)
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


@router.get(
    "/notifications",
    response_model=NotificationListResponse,
    summary="List own notifications",
)
def list_notifications(
    limit: int = 20,
    offset: int = 0,
    current_user: User = Depends(require_parent),
    db: Session = Depends(get_db),
) -> NotificationListResponse:
    from sqlalchemy import func

    safe_limit = max(1, min(limit, 100))
    safe_offset = max(0, offset)
    base_filter = (
        Notification.recipient_user_id == current_user.id,
        Notification.school_id == current_user.school_id,
    )
    total = int(
        db.scalar(select(func.count(Notification.id)).where(*base_filter)) or 0
    )
    unread_count = int(
        db.scalar(
            select(func.count(Notification.id)).where(
                *base_filter, Notification.read_at.is_(None)
            )
        )
        or 0
    )
    rows = db.scalars(
        select(Notification)
        .where(*base_filter)
        .order_by(Notification.created_at.desc())
        .limit(safe_limit)
        .offset(safe_offset)
    ).all()
    return NotificationListResponse(
        items=[
            NotificationOut(
                id=n.id,
                event_id=n.event_id,
                trip_id=n.trip_id,
                stop_id=n.stop_id,
                notification_type=n.notification_type,
                message=n.message,
                read_at=n.read_at,
                delivery_status=n.delivery_status,
                created_at=n.created_at,
            )
            for n in rows
        ],
        total=total,
        unread_count=unread_count,
    )


@router.get(
    "/notifications/unread-count",
    response_model=UnreadCountResponse,
    summary="Get unread notification count",
)
def get_unread_notification_count(
    current_user: User = Depends(require_parent),
    db: Session = Depends(get_db),
) -> UnreadCountResponse:
    from sqlalchemy import func

    unread_count = int(
        db.scalar(
            select(func.count(Notification.id)).where(
                Notification.recipient_user_id == current_user.id,
                Notification.school_id == current_user.school_id,
                Notification.read_at.is_(None),
            )
        )
        or 0
    )
    return UnreadCountResponse(unread_count=unread_count)


@router.post(
    "/notifications/{notification_id}/read",
    response_model=NotificationOut,
    dependencies=[Depends(verify_csrf)],
    summary="Mark one notification as read",
)
def mark_notification_read(
    notification_id: uuid.UUID,
    current_user: User = Depends(require_parent),
    db: Session = Depends(get_db),
) -> NotificationOut:
    notif = db.scalar(
        select(Notification).where(
            Notification.id == notification_id,
            Notification.recipient_user_id == current_user.id,
            Notification.school_id == current_user.school_id,
        )
    )
    if notif is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Notification not found"
        )
    if notif.read_at is None:
        notif.read_at = datetime.now(timezone.utc)
        db.commit()
        db.refresh(notif)
    return NotificationOut(
        id=notif.id,
        event_id=notif.event_id,
        trip_id=notif.trip_id,
        stop_id=notif.stop_id,
        notification_type=notif.notification_type,
        message=notif.message,
        read_at=notif.read_at,
        delivery_status=notif.delivery_status,
        created_at=notif.created_at,
    )


@router.post(
    "/notifications/read-all",
    response_model=UnreadCountResponse,
    dependencies=[Depends(verify_csrf)],
    summary="Mark all own notifications as read",
)
def mark_all_notifications_read(
    current_user: User = Depends(require_parent),
    db: Session = Depends(get_db),
) -> UnreadCountResponse:
    from sqlalchemy import update

    db.execute(
        update(Notification)
        .where(
            Notification.recipient_user_id == current_user.id,
            Notification.school_id == current_user.school_id,
            Notification.read_at.is_(None),
        )
        .values(read_at=datetime.now(timezone.utc))
    )
    db.commit()
    return UnreadCountResponse(unread_count=0)
