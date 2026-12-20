import enum
import uuid
from datetime import date, datetime, time
from typing import Literal

from pydantic import BaseModel, Field

from app.models import ShiftType, TripStatus
from app.schemas.gps import LatestGpsSnapshot
from app.simulator.engine import TrafficCondition


class StartTripRequest(BaseModel):
    schedule_id: uuid.UUID
    service_date: date | None = None
    simulation_mode: Literal["REAL_TIME", "DEMONSTRATION"] = "DEMONSTRATION"


class SimulatorControlsRequest(BaseModel):
    paused: bool | None = None
    target_speed_kmh: float | None = Field(default=None, ge=0.0, le=110.0)
    traffic: TrafficCondition | None = None
    gps_connected: bool | None = None


class GpsTestCaseType(str, enum.Enum):
    INVALID_COORDS = "INVALID_COORDS"
    IMPLAUSIBLE_JUMP = "IMPLAUSIBLE_JUMP"
    DELAYED_LATE = "DELAYED_LATE"
    DUPLICATE = "DUPLICATE"
    CONFLICTING_DUPLICATE = "CONFLICTING_DUPLICATE"


class InjectGpsTestRequest(BaseModel):
    test_case: GpsTestCaseType


class ScheduleOptionOut(BaseModel):
    id: uuid.UUID
    schedule_code: str
    shift: ShiftType
    departure_time: time
    route_code: str
    route_name: str


class SimInternalStateOut(BaseModel):
    latitude: float
    longitude: float
    speed_kmh: float
    traffic: TrafficCondition
    paused: bool
    gps_connected: bool
    sequence_number: int
    buffered_count: int
    dwell_remaining_sec: float
    last_observation_at: datetime | None = None
    last_validation_status: str | None = None
    last_rejection_reason: str | None = None
    completed: bool


class SimBusOverviewOut(BaseModel):
    bus_id: uuid.UUID
    bus_code: str
    registration_no: str
    schedules: list[ScheduleOptionOut]
    active_trip_id: uuid.UUID | None = None
    trip_status: TripStatus | None = None
    simulation_mode: str | None = None
    sim_state: SimInternalStateOut | None = None
    latest_verified_gps: LatestGpsSnapshot | None = None
