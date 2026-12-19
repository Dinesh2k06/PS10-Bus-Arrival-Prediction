import enum
import random
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.core.config import settings
from app.models import (
    Route,
    RouteGeometry,
    RouteStop,
    Schedule,
    ShiftType,
    Trip,
    TripStatus,
)
from app.schemas.gps import GpsIngestRequest, GpsIngestResponse
from app.services.geo import haversine_km, interpolate_point
from app.services.gps_ingest import ingest_gps_observation
from app.services.trip_service import transition_trip_status


class TrafficCondition(str, enum.Enum):
    NORMAL = "NORMAL"
    MODERATE = "MODERATE"
    HEAVY = "HEAVY"


TRAFFIC_SPEED_RANGES: dict[TrafficCondition, tuple[float, float]] = {
    TrafficCondition.NORMAL: (25.0, 45.0),
    TrafficCondition.MODERATE: (15.0, 30.0),
    TrafficCondition.HEAVY: (5.0, 15.0),
}


@dataclass
class BufferedObservation:
    bus_id: uuid.UUID
    trip_id: uuid.UUID
    latitude: float
    longitude: float
    speed_kmh: float
    timestamp: datetime
    sequence_number: int


@dataclass
class BusSimState:
    bus_id: uuid.UUID
    school_id: uuid.UUID
    trip_id: uuid.UUID
    schedule_id: uuid.UUID
    shift: ShiftType
    waypoints: list[tuple[float, float]]
    stop_waypoint_indices: set[int]
    segment_idx: int = 0
    segment_progress: float = 0.0
    latitude: float = 0.0
    longitude: float = 0.0
    speed_kmh: float = 35.0
    target_speed_kmh: float | None = None
    traffic: TrafficCondition = TrafficCondition.NORMAL
    paused: bool = False
    gps_connected: bool = True
    dwell_remaining_sec: float = 0.0
    dwell_seconds_config: float = field(
        default_factory=lambda: settings.GPS_DEFAULT_DWELL_SECONDS
    )
    sequence_number: int = 1
    last_observation_at: datetime | None = None
    last_validation_status: str | None = None
    last_rejection_reason: str | None = None
    completed: bool = False
    buffered_observations: list[BufferedObservation] = field(default_factory=list)


class GpsSimulationEngine:
    """Deterministic, wall-clock-independent GPS movement & telemetry simulator."""

    def __init__(self, seed: int = 42) -> None:
        self._rng = random.Random(seed)
        self._buses: dict[uuid.UUID, BusSimState] = {}

    def get_state(self, bus_id: uuid.UUID) -> BusSimState | None:
        return self._buses.get(bus_id)

    def list_states(self) -> list[BusSimState]:
        return list(self._buses.values())

    def remove_bus(self, bus_id: uuid.UUID) -> None:
        self._buses.pop(bus_id, None)

    def attach_active_trip(self, db: Session, trip: Trip) -> BusSimState:
        """Load ordered route geometry & stops for an active trip and initialize state."""
        schedule = db.scalar(
            select(Schedule)
            .where(Schedule.id == trip.schedule_id)
            .options(
                joinedload(Schedule.route).joinedload(Route.geometry_points),
                joinedload(Schedule.route).joinedload(Route.route_stops).joinedload(RouteStop.stop),
            )
        )
        if schedule is None or not schedule.route.geometry_points:
            raise ValueError("Schedule route geometry is missing")

        geom_pts = sorted(
            schedule.route.geometry_points, key=lambda g: g.point_sequence
        )
        waypoints = [(g.latitude, g.longitude) for g in geom_pts]

        if schedule.shift == ShiftType.EVENING:
            waypoints = list(reversed(waypoints))

        # Every intermediate waypoint except start/end represents a stop for dwell
        stop_indices = set(range(1, max(1, len(waypoints) - 1)))

        state = BusSimState(
            bus_id=trip.bus_id,
            school_id=trip.school_id,
            trip_id=trip.id,
            schedule_id=trip.schedule_id,
            shift=schedule.shift,
            waypoints=waypoints,
            stop_waypoint_indices=stop_indices,
            latitude=waypoints[0][0],
            longitude=waypoints[0][1],
            speed_kmh=32.0,
        )
        self._buses[trip.bus_id] = state
        return state

    def _effective_speed_kmh(self, state: BusSimState) -> float:
        if state.paused or state.dwell_remaining_sec > 0.0 or state.completed:
            return 0.0
        if state.target_speed_kmh is not None:
            return max(0.0, min(state.target_speed_kmh, settings.GPS_MAX_SPEED_KMH))
        low, high = TRAFFIC_SPEED_RANGES[state.traffic]
        return round(self._rng.uniform(low, high), 1)

    def advance_bus(
        self,
        bus_id: uuid.UUID,
        dt_seconds: float,
        now: datetime | None = None,
    ) -> BufferedObservation | None:
        """Advance one bus by dt_seconds and return the generated observation."""
        state = self._buses.get(bus_id)
        if state is None or state.completed:
            return None

        obs_time = now or datetime.now(timezone.utc)
        if state.paused:
            state.speed_kmh = 0.0
        elif state.dwell_remaining_sec > 0.0:
            state.speed_kmh = 0.0
            state.dwell_remaining_sec = max(0.0, state.dwell_remaining_sec - dt_seconds)
        else:
            speed = self._effective_speed_kmh(state)
            state.speed_kmh = speed
            distance_remaining_km = speed * (dt_seconds / 3600.0)

            while (
                distance_remaining_km > 0.0
                and state.segment_idx < len(state.waypoints) - 1
            ):
                p1 = state.waypoints[state.segment_idx]
                p2 = state.waypoints[state.segment_idx + 1]
                seg_len_km = max(haversine_km(p1[0], p1[1], p2[0], p2[1]), 1e-6)
                rem_on_seg = seg_len_km * (1.0 - state.segment_progress)

                if distance_remaining_km < rem_on_seg:
                    state.segment_progress += distance_remaining_km / seg_len_km
                    distance_remaining_km = 0.0
                else:
                    distance_remaining_km -= rem_on_seg
                    state.segment_idx += 1
                    state.segment_progress = 0.0
                    if state.segment_idx in state.stop_waypoint_indices:
                        state.dwell_remaining_sec = state.dwell_seconds_config
                        state.speed_kmh = 0.0
                        break

            if state.segment_idx >= len(state.waypoints) - 1:
                state.latitude, state.longitude = state.waypoints[-1]
                state.speed_kmh = 0.0
                state.completed = True
            else:
                p1 = state.waypoints[state.segment_idx]
                p2 = state.waypoints[state.segment_idx + 1]
                state.latitude, state.longitude = interpolate_point(
                    p1[0], p1[1], p2[0], p2[1], state.segment_progress
                )

        obs = BufferedObservation(
            bus_id=state.bus_id,
            trip_id=state.trip_id,
            latitude=round(state.latitude, 6),
            longitude=round(state.longitude, 6),
            speed_kmh=round(state.speed_kmh, 2),
            timestamp=obs_time,
            sequence_number=state.sequence_number,
        )
        state.sequence_number += 1
        state.last_observation_at = obs_time
        return obs

    def step_bus_and_ingest(
        self,
        db: Session,
        bus_id: uuid.UUID,
        dt_seconds: float,
        now: datetime | None = None,
    ) -> GpsIngestResponse | None:
        """Advance bus, buffer if disconnected, or ingest if GPS connected."""
        state = self._buses.get(bus_id)
        if state is None:
            return None

        obs = self.advance_bus(bus_id, dt_seconds, now=now)
        if obs is None:
            return None

        if not state.gps_connected:
            state.buffered_observations.append(obs)
            return None

        req = GpsIngestRequest(
            bus_id=obs.bus_id,
            trip_id=obs.trip_id,
            latitude=obs.latitude,
            longitude=obs.longitude,
            speed_kmh=obs.speed_kmh,
            timestamp=obs.timestamp,
            sequence_number=obs.sequence_number,
        )
        res = ingest_gps_observation(
            db, payload=req, expected_school_id=state.school_id
        )
        state.last_validation_status = res.status
        state.last_rejection_reason = res.rejection_reason

        if state.completed:
            trip = db.scalar(select(Trip).where(Trip.id == state.trip_id))
            if trip is not None and trip.status == TripStatus.ACTIVE:
                transition_trip_status(
                    db,
                    trip=trip,
                    new_status=TripStatus.COMPLETED,
                    actor_user_id=None,
                    request_id=f"sim-complete-{trip.id}",
                )
        return res

    def reconnect_and_flush(
        self, db: Session, bus_id: uuid.UUID
    ) -> list[GpsIngestResponse]:
        """Reconnect GPS and replay buffered observations in chronological order."""
        state = self._buses.get(bus_id)
        if state is None:
            return []

        state.gps_connected = True
        results: list[GpsIngestResponse] = []
        buffered = list(state.buffered_observations)
        state.buffered_observations.clear()

        for obs in buffered:
            req = GpsIngestRequest(
                bus_id=obs.bus_id,
                trip_id=obs.trip_id,
                latitude=obs.latitude,
                longitude=obs.longitude,
                speed_kmh=obs.speed_kmh,
                timestamp=obs.timestamp,
                sequence_number=obs.sequence_number,
            )
            res = ingest_gps_observation(
                db, payload=req, expected_school_id=state.school_id
            )
            state.last_validation_status = res.status
            state.last_rejection_reason = res.rejection_reason
            results.append(res)

        if state.completed:
            trip = db.scalar(select(Trip).where(Trip.id == state.trip_id))
            if trip is not None and trip.status == TripStatus.ACTIVE:
                transition_trip_status(
                    db,
                    trip=trip,
                    new_status=TripStatus.COMPLETED,
                    actor_user_id=None,
                    request_id=f"sim-complete-{trip.id}",
                )
        return results


# Shared singleton simulation engine for the modular monolith backend
sim_engine = GpsSimulationEngine(seed=42)
