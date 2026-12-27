import csv
import io
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload

from app.api.deps import get_request_id, require_admin, verify_csrf
from app.core.audit import record_access_log
from app.core.database import get_db
from app.models import (
    AccessLog,
    Bus,
    DeletionRequest,
    DeletionRequestStatus,
    Route,
    RouteDirection,
    RouteStop,
    Schedule,
    ScheduleStop,
    Stop,
    Student,
    StudentAssignment,
    TripStatus,
    User,
)
from app.schemas.auth import AccessLogItem
from app.schemas.portal import (
    AdminSummaryOut,
    BusOut,
    CsvImportResult,
    DeletionRequestOut,
    DeletionRequestReview,
    RouteOut,
    ScheduleOut,
    ScheduleStopOut,
    ScheduleStopUpdateRequest,
    StudentAssignmentOut,
    StudentSummaryOut,
)

from app.schemas.control_centre import (
    AdminBusDetailResponse,
    AdminRouteDetailOut,
    AdminScheduleDetailOut,
    AdminTripHistoryItem,
    FleetOverviewResponse,
    OfflineAnalyticsResponse,
    OutboxRetryResponse,
    RuntimeMonitoringResponse,
    ScheduleCalibrationApplyRequest,
    ScheduleCalibrationApplyResponse,
    ScheduleCalibrationAuditOut,
    ScheduleCalibrationPreviewResponse,
)
from app.services.admin_monitoring import (
    get_admin_bus_detail,
    get_fleet_overview,
    get_offline_ai_analytics,
    get_runtime_ai_monitoring,
    list_admin_routes_detail,
    list_admin_schedules_detail,
    list_admin_trips,
    retry_outbox_entry,
)
from app.services.schedule_calibration import (
    apply_schedule_calibration,
    build_schedule_calibration_preview,
    list_schedule_calibration_audits,
)

router = APIRouter(prefix="/admin", tags=["admin"])

MAX_CSV_BYTES = 1_048_576  # 1 MB
REQUIRED_CSV_HEADERS = [
    "route_code",
    "route_name",
    "direction",
    "stop_code",
    "stop_name",
    "stop_sequence",
    "latitude",
    "longitude",
    "distance_from_start_km",
]


@router.get("/summary", response_model=AdminSummaryOut, summary="School transportation counts")
def get_admin_summary(
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> AdminSummaryOut:
    sid = current_user.school_id
    return AdminSummaryOut(
        buses=db.scalar(select(func.count(Bus.id)).where(Bus.school_id == sid)) or 0,
        routes=db.scalar(select(func.count(Route.id)).where(Route.school_id == sid)) or 0,
        stops=db.scalar(select(func.count(Stop.id)).where(Stop.school_id == sid)) or 0,
        schedules=db.scalar(select(func.count(Schedule.id)).where(Schedule.school_id == sid)) or 0,
        students=db.scalar(select(func.count(Student.id)).where(Student.school_id == sid)) or 0,
        assignments=db.scalar(
            select(func.count(StudentAssignment.id)).where(StudentAssignment.school_id == sid)
        )
        or 0,
        pending_deletion_requests=db.scalar(
            select(func.count(DeletionRequest.id)).where(
                DeletionRequest.school_id == sid,
                DeletionRequest.status == DeletionRequestStatus.PENDING,
            )
        )
        or 0,
    )


@router.get("/buses", response_model=list[BusOut], summary="List school buses")
def list_buses(
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> list[BusOut]:
    buses = db.scalars(
        select(Bus)
        .where(Bus.school_id == current_user.school_id)
        .order_by(Bus.bus_code)
        .offset(offset)
        .limit(limit)
    ).all()
    return [BusOut.model_validate(b) for b in buses]


@router.get("/routes", response_model=list[RouteOut], summary="List routes and ordered stops")
def list_routes(
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> list[RouteOut]:
    routes = (
        db.scalars(
            select(Route)
            .where(Route.school_id == current_user.school_id)
            .options(joinedload(Route.route_stops).joinedload(RouteStop.stop))
            .order_by(Route.route_code)
            .offset(offset)
            .limit(limit)
        )
        .unique()
        .all()
    )
    return [RouteOut.model_validate(r) for r in routes]


@router.get("/schedules", response_model=list[ScheduleOut], summary="List schedules and stops")
def list_schedules(
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> list[ScheduleOut]:
    schedules = (
        db.scalars(
            select(Schedule)
            .where(Schedule.school_id == current_user.school_id)
            .options(
                joinedload(Schedule.bus),
                joinedload(Schedule.route).joinedload(Route.route_stops).joinedload(RouteStop.stop),
                joinedload(Schedule.schedule_stops).joinedload(ScheduleStop.stop),
            )
            .order_by(Schedule.schedule_code)
            .offset(offset)
            .limit(limit)
        )
        .unique()
        .all()
    )
    return [ScheduleOut.model_validate(s) for s in schedules]


@router.patch(
    "/schedules/{schedule_id}/stops/{stop_id}",
    response_model=ScheduleStopOut,
    dependencies=[Depends(verify_csrf)],
    summary="Edit scheduled arrival time for a stop",
)
def update_schedule_stop_arrival(
    schedule_id: uuid.UUID,
    stop_id: uuid.UUID,
    payload: ScheduleStopUpdateRequest,
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
    request_id: str = Depends(get_request_id),
) -> ScheduleStopOut:
    schedule = db.scalar(
        select(Schedule).where(
            Schedule.id == schedule_id,
            Schedule.school_id == current_user.school_id,
        )
    )
    if schedule is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Schedule not found")

    sched_stop = db.scalar(
        select(ScheduleStop)
        .where(ScheduleStop.schedule_id == schedule.id, ScheduleStop.stop_id == stop_id)
        .options(joinedload(ScheduleStop.stop))
    )
    if sched_stop is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Stop not found on schedule"
        )

    sched_stop.planned_arrival_time = payload.planned_arrival_time
    record_access_log(
        db,
        school_id=current_user.school_id,
        actor_user_id=current_user.id,
        action="UPDATE_SCHEDULE_STOP",
        resource_type="schedule_stop",
        resource_id=str(sched_stop.id),
        request_id=request_id,
        outcome="SUCCESS",
    )
    db.commit()
    db.refresh(sched_stop)
    return ScheduleStopOut.model_validate(sched_stop)


@router.get(
    "/assignments",
    response_model=list[StudentAssignmentOut],
    summary="List synthetic student transport assignments",
)
def list_assignments(
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> list[StudentAssignmentOut]:
    rows = db.scalars(
        select(StudentAssignment)
        .where(StudentAssignment.school_id == current_user.school_id)
        .options(
            joinedload(StudentAssignment.student),
            joinedload(StudentAssignment.schedule).joinedload(Schedule.bus),
            joinedload(StudentAssignment.schedule).joinedload(Schedule.route),
            joinedload(StudentAssignment.schedule).joinedload(Schedule.schedule_stops),
            joinedload(StudentAssignment.stop),
        )
        .offset(offset)
        .limit(limit)
    ).unique().all()

    result: list[StudentAssignmentOut] = []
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
            StudentAssignmentOut(
                id=row.id,
                is_active=row.is_active,
                student=StudentSummaryOut.model_validate(row.student),
                schedule_id=row.schedule_id,
                schedule_code=row.schedule.schedule_code,
                shift=row.schedule.shift,
                bus_code=row.schedule.bus.bus_code,
                route_name=row.schedule.route.name,
                stop_name=row.stop.name,
                planned_arrival_time=planned,
            )
        )
    return result


@router.post(
    "/routes/import-csv",
    response_model=CsvImportResult,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(verify_csrf)],
    summary="Import validated route and stop definitions from CSV",
)
async def import_routes_csv(
    file: UploadFile = File(...),
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
    request_id: str = Depends(get_request_id),
) -> CsvImportResult:
    raw = await file.read(MAX_CSV_BYTES + 1)
    if len(raw) > MAX_CSV_BYTES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="CSV file exceeds 1 MB limit",
        )
    if not raw.strip():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="CSV file is empty",
        )

    try:
        text_content = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="CSV must be UTF-8 encoded",
        )

    reader = csv.DictReader(io.StringIO(text_content))
    if reader.fieldnames != REQUIRED_CSV_HEADERS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid CSV headers. Expected: {','.join(REQUIRED_CSV_HEADERS)}",
        )

    grouped_rows: dict[str, list[dict]] = {}
    for line_no, row in enumerate(reader, start=2):
        route_code = (row.get("route_code") or "").strip()
        route_name = (row.get("route_name") or "").strip()
        direction_raw = (row.get("direction") or "").strip()
        stop_code = (row.get("stop_code") or "").strip()
        stop_name = (row.get("stop_name") or "").strip()

        if not all([route_code, route_name, direction_raw, stop_code, stop_name]):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Row {line_no}: missing required text field",
            )
        try:
            direction = RouteDirection(direction_raw)
            seq = int((row.get("stop_sequence") or "").strip())
            lat = float((row.get("latitude") or "").strip())
            lon = float((row.get("longitude") or "").strip())
            dist = float((row.get("distance_from_start_km") or "").strip())
        except ValueError:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Row {line_no}: invalid direction, sequence, coordinate, or distance",
            )

        if seq <= 0 or dist < 0 or not (-90 <= lat <= 90) or not (-180 <= lon <= 180):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Row {line_no}: out-of-range sequence, distance, or coordinates",
            )

        grouped_rows.setdefault(route_code, []).append(
            {
                "route_name": route_name,
                "direction": direction,
                "stop_code": stop_code,
                "stop_name": stop_name,
                "seq": seq,
                "lat": lat,
                "lon": lon,
                "dist": dist,
            }
        )

    if not grouped_rows:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="CSV contains no data rows",
        )

    # Validate sequence continuity (1..N) and duplicate stop codes per route before writing
    for rcode, items in grouped_rows.items():
        seqs = sorted(item["seq"] for item in items)
        if seqs != list(range(1, len(items) + 1)):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Route {rcode}: stop_sequence must be contiguous starting at 1",
            )
        stop_codes = [item["stop_code"] for item in items]
        if len(set(stop_codes)) != len(stop_codes):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Route {rcode}: duplicate stop_code within route",
            )

    routes_created = 0
    stops_created = 0
    route_stops_created = 0
    sid = current_user.school_id

    for rcode, items in grouped_rows.items():
        existing_route = db.scalar(
            select(Route).where(Route.school_id == sid, Route.route_code == rcode)
        )
        if existing_route is not None:
            db.rollback()
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Route {rcode} already exists",
            )

        first = items[0]
        route = Route(
            school_id=sid,
            route_code=rcode,
            name=first["route_name"],
            direction=first["direction"],
        )
        db.add(route)
        db.flush()
        routes_created += 1

        for item in sorted(items, key=lambda x: x["seq"]):
            stop = db.scalar(
                select(Stop).where(Stop.school_id == sid, Stop.stop_code == item["stop_code"])
            )
            if stop is None:
                stop = Stop(
                    school_id=sid,
                    stop_code=item["stop_code"],
                    name=item["stop_name"],
                    latitude=item["lat"],
                    longitude=item["lon"],
                    is_school_stop=False,
                )
                db.add(stop)
                db.flush()
                stops_created += 1

            db.add(
                RouteStop(
                    route_id=route.id,
                    stop_id=stop.id,
                    stop_sequence=item["seq"],
                    distance_from_start_km=item["dist"],
                )
            )
            route_stops_created += 1

    record_access_log(
        db,
        school_id=sid,
        actor_user_id=current_user.id,
        action="IMPORT_ROUTES_CSV",
        resource_type="route",
        resource_id=",".join(grouped_rows.keys())[:64],
        request_id=request_id,
        outcome="SUCCESS",
    )
    db.commit()

    return CsvImportResult(
        routes_created=routes_created,
        stops_created=stops_created,
        route_stops_created=route_stops_created,
        message="CSV imported successfully",
    )


@router.get("/access-logs", response_model=list[AccessLogItem], summary="List school access logs")
def list_access_logs(
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> list[AccessLogItem]:
    logs = db.scalars(
        select(AccessLog)
        .where(AccessLog.school_id == current_user.school_id)
        .order_by(AccessLog.created_at.desc())
        .offset(offset)
        .limit(limit)
    ).all()
    return [AccessLogItem.model_validate(entry) for entry in logs]


@router.get(
    "/deletion-requests",
    response_model=list[DeletionRequestOut],
    summary="List parent personal data deletion requests",
)
def list_deletion_requests(
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> list[DeletionRequestOut]:
    rows = db.scalars(
        select(DeletionRequest)
        .where(DeletionRequest.school_id == current_user.school_id)
        .order_by(DeletionRequest.created_at.desc())
    ).all()
    return [DeletionRequestOut.model_validate(row) for row in rows]


@router.patch(
    "/deletion-requests/{request_id_param}",
    response_model=DeletionRequestOut,
    dependencies=[Depends(verify_csrf)],
    summary="Review a parent deletion request (shared trip history is preserved)",
)
def review_deletion_request(
    request_id_param: uuid.UUID,
    payload: DeletionRequestReview,
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
    request_id: str = Depends(get_request_id),
) -> DeletionRequestOut:
    req = db.scalar(
        select(DeletionRequest).where(
            DeletionRequest.id == request_id_param,
            DeletionRequest.school_id == current_user.school_id,
        )
    )
    if req is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Deletion request not found"
        )

    req.status = payload.status
    req.review_notes = payload.review_notes
    req.reviewed_by_user_id = current_user.id
    req.reviewed_at = datetime.now(timezone.utc)

    record_access_log(
        db,
        school_id=current_user.school_id,
        actor_user_id=current_user.id,
        action="REVIEW_DELETION_REQUEST",
        resource_type="deletion_request",
        resource_id=str(req.id),
        request_id=request_id,
        outcome="SUCCESS",
    )
    db.commit()
    db.refresh(req)
    return DeletionRequestOut.model_validate(req)


@router.get(
    "/eta/overview",
    summary="Admin overview of active trip ETAs, events, and notification outbox status",
)
def get_admin_eta_overview(
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> dict:
    from sqlalchemy import func
    from app.models import EtaPrediction, EventOutbox, Trip, TripEvent, TripStatus
    from app.services.eta_service import get_cached_trip_etas
    from app.services.geo import compute_freshness
    from app.services.gps_cache import get_latest_gps_with_fallback

    active_trips = db.scalars(
        select(Trip).where(
            Trip.school_id == current_user.school_id,
            Trip.status == TripStatus.ACTIVE,
        )
    ).all()

    trip_summaries = []
    for t in active_trips:
        latest_gps = get_latest_gps_with_fallback(t.id, db)
        rec_dt = (
            datetime.fromisoformat(latest_gps["recorded_at"]) if latest_gps else None
        )
        freshness, age_sec = compute_freshness(rec_dt)
        cached_etas = get_cached_trip_etas(t.id) or []
        next_eta = next((e for e in cached_etas if not e.get("arrived")), None)
        trip_summaries.append(
            {
                "trip_id": str(t.id),
                "bus_id": str(t.bus_id),
                "freshness": freshness.value,
                "age_seconds": age_sec,
                "prediction_method": next_eta.get("prediction_method")
                if next_eta
                else "UNAVAILABLE",
                "model_version": next_eta.get("model_version") if next_eta else None,
                "next_stop_name": next_eta.get("stop_name") if next_eta else None,
                "predicted_arrival": next_eta.get("predicted_arrival")
                if next_eta
                else None,
                "delay_minutes": next_eta.get("delay_minutes") if next_eta else None,
                "delay_flag": next_eta.get("delay_flag") if next_eta else None,
            }
        )

    recent_events = db.scalars(
        select(TripEvent)
        .where(TripEvent.school_id == current_user.school_id)
        .order_by(TripEvent.created_at.desc())
        .limit(20)
    ).all()

    outbox_counts = dict(
        db.execute(
            select(EventOutbox.delivery_status, func.count(EventOutbox.id))
            .where(EventOutbox.school_id == current_user.school_id)
            .group_by(EventOutbox.delivery_status)
        ).all()
    )
    failed_outbox = db.scalars(
        select(EventOutbox)
        .where(
            EventOutbox.school_id == current_user.school_id,
            EventOutbox.delivery_status == "FAILED",
        )
        .order_by(EventOutbox.updated_at.desc())
        .limit(10)
    ).all()

    return {
        "active_trips": trip_summaries,
        "recent_events": [
            {
                "id": str(ev.id),
                "logical_event_id": ev.logical_event_id,
                "trip_id": str(ev.trip_id),
                "stop_id": str(ev.stop_id) if ev.stop_id else None,
                "event_type": ev.event_type,
                "event_timestamp": ev.event_timestamp.isoformat(),
                "payload": ev.payload,
            }
            for ev in recent_events
        ],
        "outbox_counts": outbox_counts,
        "failed_outbox": [
            {
                "id": str(o.id),
                "event_id": str(o.event_id),
                "attempt_count": o.attempt_count,
                "last_error": o.last_error,
            }
            for o in failed_outbox
        ],
    }


@router.get(
    "/fleet/overview",
    response_model=FleetOverviewResponse,
    summary="Fleet overview KPIs, all-bus live states, and recent events",
)
def admin_fleet_overview(
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> FleetOverviewResponse:
    return get_fleet_overview(db, current_user.school_id)


@router.get(
    "/buses/{bus_id}/detail",
    response_model=AdminBusDetailResponse,
    summary="Detailed bus view with Smart Journey state and stop ETAs",
)
def admin_bus_detail(
    bus_id: uuid.UUID,
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> AdminBusDetailResponse:
    return get_admin_bus_detail(db, current_user.school_id, bus_id)


@router.get(
    "/trips",
    response_model=list[AdminTripHistoryItem],
    summary="List active, scheduled, completed, and cancelled trips",
)
def admin_list_trips(
    status_filter: TripStatus | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> list[AdminTripHistoryItem]:
    return list_admin_trips(
        db,
        current_user.school_id,
        status_filter=status_filter,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/routes/detail",
    response_model=list[AdminRouteDetailOut],
    summary="List routes with direction origins, stops, landmarks, and distances",
)
def admin_routes_detail(
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> list[AdminRouteDetailOut]:
    return list_admin_routes_detail(db, current_user.school_id)


@router.get(
    "/schedules/detail",
    response_model=list[AdminScheduleDetailOut],
    summary="List schedules with duration and depot-to-first-stop feasibility checks",
)
def admin_schedules_detail(
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> list[AdminScheduleDetailOut]:
    return list_admin_schedules_detail(db, current_user.school_id)


@router.get(
    "/ai/offline-analytics",
    response_model=OfflineAnalyticsResponse,
    summary="Offline ML evaluation metrics for V2 and preserved V1 models",
)
def admin_offline_analytics(
    current_user: User = Depends(require_admin),
) -> OfflineAnalyticsResponse:
    return get_offline_ai_analytics()


@router.get(
    "/ai/runtime-monitoring",
    response_model=RuntimeMonitoringResponse,
    summary="Runtime prediction monitoring comparing persisted ETAs against verified arrivals",
)
def admin_runtime_monitoring(
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> RuntimeMonitoringResponse:
    return get_runtime_ai_monitoring(db, current_user.school_id)


@router.post(
    "/outbox/{outbox_id}/retry",
    response_model=OutboxRetryResponse,
    dependencies=[Depends(verify_csrf)],
    summary="Audited, idempotent retry for a failed outbox delivery entry",
)
def admin_retry_outbox(
    outbox_id: uuid.UUID,
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
    request_id: str = Depends(get_request_id),
) -> OutboxRetryResponse:
    return retry_outbox_entry(
        db,
        school_id=current_user.school_id,
        outbox_id=outbox_id,
        actor_user_id=current_user.id,
        request_id=request_id,
    )


@router.get(
    "/schedules/calibration-preview",
    response_model=ScheduleCalibrationPreviewResponse,
    summary="Preview route-specific schedule calibration recommendations without modifying schedules",
)
def admin_schedule_calibration_preview(
    buffer_seconds_per_segment: int = Query(default=30, ge=0, le=300),
    min_segment_seconds: int = Query(default=120, ge=60, le=600),
    dwell_override_seconds: int | None = Query(default=None, ge=0, le=300),
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> ScheduleCalibrationPreviewResponse:
    return build_schedule_calibration_preview(
        db,
        school_id=current_user.school_id,
        buffer_seconds_per_segment=buffer_seconds_per_segment,
        min_segment_seconds=min_segment_seconds,
        dwell_override_seconds=dwell_override_seconds,
    )


@router.post(
    "/schedules/calibration-apply",
    response_model=ScheduleCalibrationApplyResponse,
    dependencies=[Depends(verify_csrf)],
    summary="Apply approved route-specific schedule calibration to future trips with audit snapshot",
)
def admin_schedule_calibration_apply(
    payload: ScheduleCalibrationApplyRequest,
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
    request_id: str = Depends(get_request_id),
) -> ScheduleCalibrationApplyResponse:
    return apply_schedule_calibration(
        db,
        school_id=current_user.school_id,
        actor_user_id=current_user.id,
        request_id=request_id,
        confirm_apply=payload.confirm_apply,
        schedule_ids=payload.schedule_ids,
        buffer_seconds_per_segment=payload.buffer_seconds_per_segment,
        min_segment_seconds=payload.min_segment_seconds,
        dwell_override_seconds=payload.dwell_override_seconds,
    )


@router.get(
    "/schedules/calibration-audits",
    response_model=list[ScheduleCalibrationAuditOut],
    summary="List historical schedule calibration audit snapshots",
)
def admin_schedule_calibration_audits(
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> list[ScheduleCalibrationAuditOut]:
    return list_schedule_calibration_audits(db, current_user.school_id)


@router.get(
    "/system-health",
    summary="Admin-only verified system health diagnostics",
)
def admin_system_health(
    current_user: User = Depends(require_admin),
) -> dict[str, object]:
    from datetime import datetime, timezone
    from app.core.config import settings
    from app.core.database import check_postgres_connection
    from app.core.redis_client import check_redis_connection
    from app.ml.runtime_service import runtime_ml_service
    from app.simulator.runner import sim_runner
    from app.workers.embedded import embedded_worker

    pg_ok, _ = check_postgres_connection()
    redis_ok, _ = check_redis_connection()

    sim_diag = sim_runner.get_diagnostics()

    if settings.ENABLE_EMBEDDED_WORKER:
        emb_running = bool(
            getattr(embedded_worker, "_task", None) is not None
            and not embedded_worker._task.done()
        )
        worker_status = "Healthy" if emb_running else "Unavailable"
        worker_detail = "Embedded in-process worker active" if emb_running else "Embedded worker stopped"
    elif not redis_ok:
        worker_status = "Unknown"
        worker_detail = "Cannot probe Celery worker without Redis"
    else:
        try:
            from app.workers.celery_app import celery_app

            replies = celery_app.control.ping(timeout=1.0)
            if replies:
                worker_status = "Healthy"
                worker_detail = f"{len(replies)} Celery worker(s) responding"
            else:
                worker_status = "Degraded"
                worker_detail = "No Celery worker ping reply"
        except Exception:
            worker_status = "Unknown"
            worker_detail = "Worker status probe unavailable"

    return {
        "checked_at": datetime.now(timezone.utc).isoformat(),
        "services": [
            {
                "key": "backend_api",
                "label": "Backend API",
                "status": "Healthy",
                "detail": f"FastAPI {settings.PROJECT_VERSION} ({settings.ENVIRONMENT})",
            },
            {
                "key": "postgres",
                "label": "PostgreSQL Database",
                "status": "Healthy" if pg_ok else "Unavailable",
                "detail": "Connected" if pg_ok else "Connection check failed",
            },
            {
                "key": "redis",
                "label": "Redis Connectivity",
                "status": "Healthy" if redis_ok else "Unavailable",
                "detail": "Connected" if redis_ok else "Connection check failed",
            },
            {
                "key": "ai_model",
                "label": "AI Model Readiness",
                "status": "Healthy" if runtime_ml_service.is_ready else "Degraded",
                "detail": (
                    f"LightGBM {runtime_ml_service.model_version}"
                    if runtime_ml_service.is_ready
                    else "Historical baseline fallback"
                ),
            },
            {
                "key": "gps_simulator",
                "label": "GPS Simulator",
                "status": sim_diag["status"],
                "detail": sim_diag["detail"],
                "metrics": {
                    "runner_initialized": sim_diag["runner_initialized"],
                    "tick_loop_executing": sim_diag["tick_loop_executing"],
                    "active_simulation_trips": sim_diag["active_simulation_trips"],
                    "last_successful_tick_at": sim_diag["last_successful_tick_at"],
                    "last_successful_gps_ingest_at": sim_diag[
                        "last_successful_gps_ingest_at"
                    ],
                    "recent_error_count": sim_diag["recent_error_count"],
                },
            },
            {
                "key": "background_worker",
                "label": "Background Worker",
                "status": worker_status,
                "detail": worker_detail,
            },
        ],
    }
