"""Predefined repeatable demonstration scenarios for E3 Control Centre."""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.core.audit import record_access_log
from app.models import (
    Bus,
    Schedule,
    ShiftType,
    Trip,
    TripStatus,
)
from app.schemas.control_centre import DemoScenarioResult
from app.services.trip_service import create_trip_from_schedule, transition_trip_status
from app.simulator.engine import TrafficCondition, sim_engine

SCENARIO_DESCRIPTIONS = {
    "normal_journey": "Starts a demonstration morning trip under normal traffic and advances 6 GPS ticks.",
    "heavy_traffic": "Starts a demonstration morning trip under heavy traffic (10 km/h) and advances 6 GPS ticks.",
    "gps_failure": "Advances a trip with live GPS, then disconnects GPS while the bus keeps moving.",
    "gps_recovery": "Reconnects a disconnected GPS feed and flushes buffered observations.",
    "approaching_stop": "Advances a demonstration trip along the route towards the first passenger stop.",
    "journey_completion": "Simulates a full demonstration trip through to verified destination arrival.",
    "multi_bus": "Operates multiple buses concurrently in demonstration mode for fleet monitoring.",
}


def _cancel_active_if_confirmed(
    db: Session,
    *,
    school_id: uuid.UUID,
    bus_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    request_id: str,
    confirm_override: bool,
) -> Trip | None:
    active = db.scalar(
        select(Trip).where(
            Trip.school_id == school_id,
            Trip.bus_id == bus_id,
            Trip.status == TripStatus.ACTIVE,
        )
    )
    if active is None:
        return None
    if not confirm_override:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                "An active trip already exists for this bus. "
                "Confirm override to cancel the active trip before starting the scenario."
            ),
        )
    transition_trip_status(
        db,
        trip=active,
        new_status=TripStatus.CANCELLED,
        actor_user_id=actor_user_id,
        request_id=request_id,
    )
    sim_engine.remove_bus(bus_id)
    return None


def _start_demo_trip(
    db: Session,
    *,
    school_id: uuid.UUID,
    bus: Bus,
    actor_user_id: uuid.UUID,
    request_id: str,
    shift: ShiftType = ShiftType.MORNING,
) -> Trip:
    schedule = db.scalar(
        select(Schedule)
        .where(
            Schedule.school_id == school_id,
            Schedule.bus_id == bus.id,
            Schedule.shift == shift,
            Schedule.is_active.is_(True),
        )
        .order_by(Schedule.schedule_code)
        .limit(1)
    )
    if schedule is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No active {shift.value} schedule found for {bus.bus_code}",
        )
    svc_date = datetime.now(ZoneInfo("Asia/Kolkata")).date()
    trip = create_trip_from_schedule(
        db,
        school_id=school_id,
        schedule_id=schedule.id,
        service_date=svc_date,
        actor_user_id=actor_user_id,
        request_id=request_id,
        auto_start=True,
        simulation_mode="DEMONSTRATION",
    )
    sim_engine.attach_active_trip(db, trip)
    return trip


def run_demo_scenario(
    db: Session,
    *,
    school_id: uuid.UUID,
    scenario_name: str,
    actor_user_id: uuid.UUID,
    request_id: str,
    confirm_override: bool = False,
    bus_id: uuid.UUID | None = None,
) -> DemoScenarioResult:
    if scenario_name not in SCENARIO_DESCRIPTIONS:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Unknown scenario '{scenario_name}'",
        )

    buses = db.scalars(
        select(Bus)
        .where(Bus.school_id == school_id, Bus.is_active.is_(True))
        .order_by(Bus.bus_code)
    ).all()
    if not buses:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="No active buses available"
        )

    target_bus = (
        next((b for b in buses if b.id == bus_id), None) if bus_id else buses[0]
    )
    if target_bus is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Target bus not found"
        )

    now = datetime.now(timezone.utc)
    started_trips: list[uuid.UUID] = []
    affected_buses: list[str] = []
    steps_executed = 0

    if scenario_name in {"normal_journey", "heavy_traffic", "approaching_stop"}:
        _cancel_active_if_confirmed(
            db,
            school_id=school_id,
            bus_id=target_bus.id,
            actor_user_id=actor_user_id,
            request_id=request_id,
            confirm_override=confirm_override,
        )
        trip = _start_demo_trip(
            db,
            school_id=school_id,
            bus=target_bus,
            actor_user_id=actor_user_id,
            request_id=request_id,
        )
        started_trips.append(trip.id)
        affected_buses.append(target_bus.bus_code)
        state = sim_engine.get_state(target_bus.id)
        if state is not None and scenario_name == "heavy_traffic":
            state.traffic = TrafficCondition.HEAVY
            state.target_speed_kmh = 10.0

        tick_count = 18 if scenario_name == "approaching_stop" else 6
        start_ts = now - timedelta(seconds=tick_count * 10)
        sim_engine.step_bus_and_ingest(
            db, target_bus.id, dt_seconds=0.0, now=start_ts
        )
        steps_executed += 1
        for idx in range(1, tick_count + 1):
            sim_engine.step_bus_and_ingest(
                db,
                target_bus.id,
                dt_seconds=10.0,
                now=start_ts + timedelta(seconds=idx * 10),
            )
            steps_executed += 1

    elif scenario_name == "gps_failure":
        _cancel_active_if_confirmed(
            db,
            school_id=school_id,
            bus_id=target_bus.id,
            actor_user_id=actor_user_id,
            request_id=request_id,
            confirm_override=confirm_override,
        )
        trip = _start_demo_trip(
            db,
            school_id=school_id,
            bus=target_bus,
            actor_user_id=actor_user_id,
            request_id=request_id,
        )
        started_trips.append(trip.id)
        affected_buses.append(target_bus.bus_code)
        start_ts = now - timedelta(seconds=90)
        sim_engine.step_bus_and_ingest(db, target_bus.id, dt_seconds=0.0, now=start_ts)
        steps_executed += 1
        for idx in range(1, 4):
            sim_engine.step_bus_and_ingest(
                db,
                target_bus.id,
                dt_seconds=10.0,
                now=start_ts + timedelta(seconds=idx * 10),
            )
            steps_executed += 1
        state = sim_engine.get_state(target_bus.id)
        if state is not None:
            state.gps_connected = False
        for idx in range(4, 10):
            sim_engine.step_bus_and_ingest(
                db,
                target_bus.id,
                dt_seconds=10.0,
                now=start_ts + timedelta(seconds=idx * 10),
            )
            steps_executed += 1

    elif scenario_name == "gps_recovery":
        active = db.scalar(
            select(Trip).where(
                Trip.school_id == school_id,
                Trip.bus_id == target_bus.id,
                Trip.status == TripStatus.ACTIVE,
            )
        )
        if active is not None:
            if sim_engine.get_state(target_bus.id) is None:
                sim_engine.attach_active_trip(db, active)
            state = sim_engine.get_state(target_bus.id)
            if state is not None and not state.gps_connected:
                flushed = sim_engine.reconnect_and_flush(db, target_bus.id)
                steps_executed += len(flushed)
                affected_buses.append(target_bus.bus_code)
            else:
                # Disconnect briefly and recover on confirmation
                _cancel_active_if_confirmed(
                    db,
                    school_id=school_id,
                    bus_id=target_bus.id,
                    actor_user_id=actor_user_id,
                    request_id=request_id,
                    confirm_override=confirm_override,
                )
                active = None
        if active is None:
            trip = _start_demo_trip(
                db,
                school_id=school_id,
                bus=target_bus,
                actor_user_id=actor_user_id,
                request_id=request_id,
            )
            started_trips.append(trip.id)
            affected_buses.append(target_bus.bus_code)
            start_ts = now - timedelta(seconds=70)
            sim_engine.step_bus_and_ingest(
                db, target_bus.id, dt_seconds=0.0, now=start_ts
            )
            state = sim_engine.get_state(target_bus.id)
            if state is not None:
                state.gps_connected = False
            for idx in range(1, 5):
                sim_engine.step_bus_and_ingest(
                    db,
                    target_bus.id,
                    dt_seconds=10.0,
                    now=start_ts + timedelta(seconds=idx * 10),
                )
            flushed = sim_engine.reconnect_and_flush(db, target_bus.id)
            steps_executed += 1 + len(flushed)

    elif scenario_name == "journey_completion":
        _cancel_active_if_confirmed(
            db,
            school_id=school_id,
            bus_id=target_bus.id,
            actor_user_id=actor_user_id,
            request_id=request_id,
            confirm_override=confirm_override,
        )
        trip = _start_demo_trip(
            db,
            school_id=school_id,
            bus=target_bus,
            actor_user_id=actor_user_id,
            request_id=request_id,
        )
        started_trips.append(trip.id)
        affected_buses.append(target_bus.bus_code)
        state = sim_engine.get_state(target_bus.id)
        if state is not None:
            state.target_speed_kmh = 50.0
        max_ticks = 90
        start_ts = now - timedelta(seconds=max_ticks * 30)
        sim_engine.step_bus_and_ingest(db, target_bus.id, dt_seconds=0.0, now=start_ts)
        steps_executed += 1
        for idx in range(1, max_ticks + 1):
            sim_engine.step_bus_and_ingest(
                db,
                target_bus.id,
                dt_seconds=30.0,
                now=start_ts + timedelta(seconds=idx * 30),
            )
            steps_executed += 1
            db.refresh(trip)
            if trip.status == TripStatus.COMPLETED:
                break

    elif scenario_name == "multi_bus":
        target_buses = buses[:3]
        for b in target_buses:
            _cancel_active_if_confirmed(
                db,
                school_id=school_id,
                bus_id=b.id,
                actor_user_id=actor_user_id,
                request_id=request_id,
                confirm_override=confirm_override,
            )
        start_ts = now - timedelta(seconds=40)
        for b in target_buses:
            trip = _start_demo_trip(
                db,
                school_id=school_id,
                bus=b,
                actor_user_id=actor_user_id,
                request_id=request_id,
            )
            started_trips.append(trip.id)
            affected_buses.append(b.bus_code)
            sim_engine.step_bus_and_ingest(db, b.id, dt_seconds=0.0, now=start_ts)
            steps_executed += 1
            for idx in range(1, 5):
                sim_engine.step_bus_and_ingest(
                    db,
                    b.id,
                    dt_seconds=10.0,
                    now=start_ts + timedelta(seconds=idx * 10),
                )
                steps_executed += 1

    record_access_log(
        db,
        school_id=school_id,
        actor_user_id=actor_user_id,
        action=f"RUN_DEMO_SCENARIO_{scenario_name.upper()}",
        resource_type="simulator",
        resource_id=target_bus.bus_code,
        request_id=request_id,
        outcome="SUCCESS",
    )
    db.commit()

    return DemoScenarioResult(
        scenario=scenario_name,
        description=SCENARIO_DESCRIPTIONS[scenario_name],
        affected_buses=affected_buses,
        started_trips=started_trips,
        steps_executed=steps_executed,
        note="Demonstration mode scenario executed through standard GPS ingestion and ETA pipelines.",
    )
