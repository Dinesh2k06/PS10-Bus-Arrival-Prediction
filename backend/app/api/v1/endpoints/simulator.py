import uuid
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.api.deps import get_request_id, require_admin, verify_csrf
from app.core.database import get_db
from app.models import Bus, GpsRecord, Schedule, Trip, TripStatus, User
from app.schemas.control_centre import DemoScenarioRequest, DemoScenarioResult
from app.schemas.gps import GpsIngestRequest, GpsIngestResponse, GpsRecordOut, LatestGpsSnapshot
from app.schemas.portal import ActiveTripOut
from app.schemas.simulator import (
    GpsTestCaseType,
    InjectGpsTestRequest,
    ScheduleOptionOut,
    SimBusOverviewOut,
    SimInternalStateOut,
    SimulatorControlsRequest,
    StartTripRequest,
)
from app.services.demo_scenarios import run_demo_scenario
from app.services.geo import compute_freshness
from app.services.gps_cache import get_latest_gps_with_fallback
from app.services.gps_ingest import ingest_gps_observation
from app.services.trip_service import create_trip_from_schedule, transition_trip_status
from app.simulator.engine import sim_engine

router = APIRouter(prefix="/admin/simulator", tags=["admin-simulator"])


def _build_latest_snapshot(trip_id: uuid.UUID, db: Session) -> LatestGpsSnapshot | None:
    raw = get_latest_gps_with_fallback(trip_id, db)
    if raw is None:
        return None
    rec_dt = datetime.fromisoformat(raw["recorded_at"])
    rcv_dt = datetime.fromisoformat(raw["received_at"])
    freshness, age_sec = compute_freshness(rec_dt)
    return LatestGpsSnapshot(
        bus_id=uuid.UUID(raw["bus_id"]),
        trip_id=uuid.UUID(raw["trip_id"]),
        latitude=raw["latitude"],
        longitude=raw["longitude"],
        speed_kmh=raw["speed_kmh"],
        recorded_at=rec_dt,
        received_at=rcv_dt,
        sequence_number=raw["sequence_number"],
        freshness=freshness,
        age_seconds=age_sec,
    )


@router.get(
    "/buses",
    response_model=list[SimBusOverviewOut],
    summary="List simulated buses, schedules, internal state, and latest verified GPS",
)
def list_simulator_buses(
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> list[SimBusOverviewOut]:
    sid = current_user.school_id
    buses = db.scalars(
        select(Bus).where(Bus.school_id == sid).order_by(Bus.bus_code)
    ).all()
    schedules = (
        db.scalars(
            select(Schedule)
            .where(Schedule.school_id == sid)
            .options(joinedload(Schedule.route))
            .order_by(Schedule.schedule_code)
        )
        .unique()
        .all()
    )
    active_trips = db.scalars(
        select(Trip).where(Trip.school_id == sid, Trip.status == TripStatus.ACTIVE)
    ).all()
    trip_by_bus = {t.bus_id: t for t in active_trips}

    sched_by_bus: dict[uuid.UUID, list[ScheduleOptionOut]] = {}
    for s in schedules:
        sched_by_bus.setdefault(s.bus_id, []).append(
            ScheduleOptionOut(
                id=s.id,
                schedule_code=s.schedule_code,
                shift=s.shift,
                departure_time=s.departure_time,
                route_code=s.route.route_code,
                route_name=s.route.name,
            )
        )

    result: list[SimBusOverviewOut] = []
    for bus in buses:
        trip = trip_by_bus.get(bus.id)
        if trip is not None and sim_engine.get_state(bus.id) is None:
            sim_engine.attach_active_trip(db, trip)
        state = sim_engine.get_state(bus.id)
        sim_out = (
            SimInternalStateOut(
                latitude=state.latitude,
                longitude=state.longitude,
                speed_kmh=state.speed_kmh,
                traffic=state.traffic,
                paused=state.paused,
                gps_connected=state.gps_connected,
                sequence_number=state.sequence_number,
                buffered_count=len(state.buffered_observations),
                dwell_remaining_sec=state.dwell_remaining_sec,
                last_observation_at=state.last_observation_at,
                last_validation_status=state.last_validation_status,
                last_rejection_reason=state.last_rejection_reason,
                completed=state.completed,
            )
            if state is not None and trip is not None
            else None
        )
        latest = _build_latest_snapshot(trip.id, db) if trip is not None else None
        result.append(
            SimBusOverviewOut(
                bus_id=bus.id,
                bus_code=bus.bus_code,
                registration_no=bus.registration_no,
                schedules=sched_by_bus.get(bus.id, []),
                active_trip_id=trip.id if trip else None,
                trip_status=trip.status if trip else None,
                simulation_mode=trip.simulation_mode if trip else None,
                sim_state=sim_out,
                latest_verified_gps=latest,
            )
        )
    return result


@router.post(
    "/trips/start",
    response_model=ActiveTripOut,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(verify_csrf)],
    summary="Create and start a simulated trip from a predefined schedule",
)
def start_simulated_trip(
    payload: StartTripRequest,
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
    request_id: str = Depends(get_request_id),
) -> ActiveTripOut:
    svc_date = payload.service_date or datetime.now(ZoneInfo("Asia/Kolkata")).date()
    trip = create_trip_from_schedule(
        db,
        school_id=current_user.school_id,
        schedule_id=payload.schedule_id,
        service_date=svc_date,
        actor_user_id=current_user.id,
        request_id=request_id,
        auto_start=True,
        simulation_mode=payload.simulation_mode,
    )
    sim_engine.attach_active_trip(db, trip)
    # Emit initial GPS observation 10s back so an immediate manual step has 10s elapsed
    sim_engine.step_bus_and_ingest(
        db,
        trip.bus_id,
        dt_seconds=0.0,
        now=datetime.now(timezone.utc) - timedelta(seconds=10),
    )
    return ActiveTripOut.model_validate(trip)


@router.post(
    "/buses/{bus_id}/step",
    response_model=GpsIngestResponse | None,
    dependencies=[Depends(verify_csrf)],
    summary="Advance a simulated bus by one 10-second tick",
)
def step_simulated_bus(
    bus_id: uuid.UUID,
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> GpsIngestResponse | None:
    bus = db.scalar(
        select(Bus).where(Bus.id == bus_id, Bus.school_id == current_user.school_id)
    )
    if bus is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Bus not found")
    state = sim_engine.get_state(bus_id)
    if state is None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="No active simulated trip for bus"
        )
    return sim_engine.step_bus_and_ingest(db, bus_id, dt_seconds=10.0)


@router.patch(
    "/buses/{bus_id}/controls",
    response_model=SimInternalStateOut,
    dependencies=[Depends(verify_csrf)],
    summary="Update simulator speed, traffic, pause/resume, or GPS connection state",
)
def update_simulator_controls(
    bus_id: uuid.UUID,
    payload: SimulatorControlsRequest,
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> SimInternalStateOut:
    bus = db.scalar(
        select(Bus).where(Bus.id == bus_id, Bus.school_id == current_user.school_id)
    )
    if bus is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Bus not found")

    state = sim_engine.get_state(bus_id)
    if state is None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="No active simulated trip for this bus",
        )

    if payload.paused is not None:
        state.paused = payload.paused
    if payload.traffic is not None:
        state.traffic = payload.traffic
        # Clear fixed speed override when switching traffic unless speed is also passed
        if payload.target_speed_kmh is None:
            state.target_speed_kmh = None
    if payload.target_speed_kmh is not None:
        state.target_speed_kmh = payload.target_speed_kmh

    if payload.gps_connected is not None:
        if payload.gps_connected and not state.gps_connected:
            sim_engine.reconnect_and_flush(db, bus_id)
        else:
            state.gps_connected = payload.gps_connected

    return SimInternalStateOut(
        latitude=state.latitude,
        longitude=state.longitude,
        speed_kmh=state.speed_kmh,
        traffic=state.traffic,
        paused=state.paused,
        gps_connected=state.gps_connected,
        sequence_number=state.sequence_number,
        buffered_count=len(state.buffered_observations),
        dwell_remaining_sec=state.dwell_remaining_sec,
        last_observation_at=state.last_observation_at,
        last_validation_status=state.last_validation_status,
        last_rejection_reason=state.last_rejection_reason,
        completed=state.completed,
    )


@router.post(
    "/buses/{bus_id}/inject-test",
    response_model=GpsIngestResponse,
    dependencies=[Depends(verify_csrf)],
    summary="Inject controlled synthetic GPS test cases for validation verification",
)
def inject_gps_test_case(
    bus_id: uuid.UUID,
    payload: InjectGpsTestRequest,
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> GpsIngestResponse:
    state = sim_engine.get_state(bus_id)
    if state is None or state.school_id != current_user.school_id:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="No active simulated trip for this bus",
        )

    now = datetime.now(timezone.utc)
    if payload.test_case == GpsTestCaseType.INVALID_COORDS:
        req = GpsIngestRequest(
            bus_id=bus_id,
            trip_id=state.trip_id,
            latitude=120.0,
            longitude=76.95,
            speed_kmh=30.0,
            timestamp=now,
            sequence_number=state.sequence_number,
        )
        state.sequence_number += 1
    elif payload.test_case == GpsTestCaseType.IMPLAUSIBLE_JUMP:
        req = GpsIngestRequest(
            bus_id=bus_id,
            trip_id=state.trip_id,
            latitude=13.0827,  # ~500 km away in Chennai
            longitude=80.2707,
            speed_kmh=35.0,
            timestamp=now,
            sequence_number=state.sequence_number,
        )
        state.sequence_number += 1
    elif payload.test_case == GpsTestCaseType.DELAYED_LATE:
        req = GpsIngestRequest(
            bus_id=bus_id,
            trip_id=state.trip_id,
            latitude=state.latitude,
            longitude=state.longitude,
            speed_kmh=25.0,
            timestamp=now - timedelta(seconds=45),
            sequence_number=state.sequence_number,
        )
        state.sequence_number += 1
    else:
        latest = db.scalar(
            select(GpsRecord)
            .where(GpsRecord.trip_id == state.trip_id)
            .order_by(GpsRecord.sequence_number.desc())
            .limit(1)
        )
        if latest is None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="No existing GPS record to duplicate",
            )
        lat = (
            latest.latitude
            if payload.test_case == GpsTestCaseType.DUPLICATE
            else latest.latitude + 0.01
        )
        req = GpsIngestRequest(
            bus_id=bus_id,
            trip_id=state.trip_id,
            latitude=lat,
            longitude=latest.longitude,
            speed_kmh=latest.speed_kmh,
            timestamp=latest.recorded_at,
            sequence_number=latest.sequence_number,
        )

    res = ingest_gps_observation(db, payload=req, expected_school_id=state.school_id)
    state.last_validation_status = res.status
    state.last_rejection_reason = res.rejection_reason
    return res


@router.post(
    "/trips/{trip_id}/complete",
    response_model=ActiveTripOut,
    dependencies=[Depends(verify_csrf)],
    summary="Complete an active trip",
)
def complete_trip(
    trip_id: uuid.UUID,
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
    request_id: str = Depends(get_request_id),
) -> ActiveTripOut:
    trip = db.scalar(
        select(Trip).where(Trip.id == trip_id, Trip.school_id == current_user.school_id)
    )
    if trip is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Trip not found")
    updated = transition_trip_status(
        db,
        trip=trip,
        new_status=TripStatus.COMPLETED,
        actor_user_id=current_user.id,
        request_id=request_id,
    )
    sim_engine.remove_bus(trip.bus_id)
    return ActiveTripOut.model_validate(updated)


@router.post(
    "/trips/{trip_id}/cancel",
    response_model=ActiveTripOut,
    dependencies=[Depends(verify_csrf)],
    summary="Cancel a scheduled or active trip",
)
def cancel_trip(
    trip_id: uuid.UUID,
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
    request_id: str = Depends(get_request_id),
) -> ActiveTripOut:
    trip = db.scalar(
        select(Trip).where(Trip.id == trip_id, Trip.school_id == current_user.school_id)
    )
    if trip is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Trip not found")
    updated = transition_trip_status(
        db,
        trip=trip,
        new_status=TripStatus.CANCELLED,
        actor_user_id=current_user.id,
        request_id=request_id,
    )
    sim_engine.remove_bus(trip.bus_id)
    return ActiveTripOut.model_validate(updated)


@router.get(
    "/trips/{trip_id}/gps-history",
    response_model=list[GpsRecordOut],
    summary="View recent GPS history and validation outcomes for a trip",
)
def list_trip_gps_history(
    trip_id: uuid.UUID,
    limit: int = Query(default=50, ge=1, le=200),
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> list[GpsRecordOut]:
    trip = db.scalar(
        select(Trip).where(Trip.id == trip_id, Trip.school_id == current_user.school_id)
    )
    if trip is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Trip not found")
    rows = db.scalars(
        select(GpsRecord)
        .where(GpsRecord.trip_id == trip_id)
        .order_by(GpsRecord.sequence_number.desc())
        .limit(limit)
    ).all()
    return [GpsRecordOut.model_validate(r) for r in rows]


@router.post(
    "/scenarios/{scenario_name}",
    response_model=DemoScenarioResult,
    dependencies=[Depends(verify_csrf)],
    summary="Run a predefined repeatable demonstration scenario",
)
def trigger_demo_scenario(
    scenario_name: str,
    payload: DemoScenarioRequest,
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
    request_id: str = Depends(get_request_id),
) -> DemoScenarioResult:
    return run_demo_scenario(
        db,
        school_id=current_user.school_id,
        scenario_name=scenario_name,
        actor_user_id=current_user.id,
        request_id=request_id,
        confirm_override=payload.confirm_override,
        bus_id=payload.bus_id,
    )
