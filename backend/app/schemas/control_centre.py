import uuid
from datetime import date, datetime, time
from typing import Any

from pydantic import BaseModel

from app.models import RouteDirection, ShiftType, TripStatus
from app.schemas.eta import StopEtaPrediction
from app.schemas.gps import LatestGpsSnapshot
from app.schemas.journey import SmartJourneyResponse


class FleetBusStateOut(BaseModel):
    bus_id: uuid.UUID
    bus_code: str
    registration_no: str
    capacity: int
    is_active: bool
    trip_id: uuid.UUID | None = None
    trip_status: TripStatus | None = None
    simulation_mode: str | None = None
    schedule_code: str | None = None
    route_id: uuid.UUID | None = None
    route_code: str | None = None
    route_name: str | None = None
    direction: ShiftType | None = None
    latest_gps: LatestGpsSnapshot | None = None
    gps_freshness: str = "UNAVAILABLE"
    speed_kmh: float | None = None
    is_delayed: bool = False
    delay_minutes: float | None = None
    next_stop_name: str | None = None
    predicted_arrival: datetime | None = None


class FleetKpisOut(BaseModel):
    total_buses: int
    active_trips: int
    inactive_buses: int
    delayed_buses: int
    live_gps_buses: int
    stale_gps_buses: int
    unavailable_gps_buses: int
    completed_trips: int
    recent_events_count: int


class FleetRecentEventOut(BaseModel):
    id: uuid.UUID
    logical_event_id: str
    trip_id: uuid.UUID
    bus_code: str | None = None
    stop_id: uuid.UUID | None = None
    event_type: str
    event_timestamp: datetime
    payload: dict[str, Any]


class FleetOverviewResponse(BaseModel):
    server_time: datetime
    kpis: FleetKpisOut
    buses: list[FleetBusStateOut]
    recent_events: list[FleetRecentEventOut]


class AdminBusDetailResponse(BaseModel):
    server_time: datetime
    bus_state: FleetBusStateOut
    journey: SmartJourneyResponse | None = None
    etas: list[StopEtaPrediction] = []


class AdminTripHistoryItem(BaseModel):
    id: uuid.UUID
    bus_id: uuid.UUID
    bus_code: str
    route_code: str
    route_name: str
    schedule_id: uuid.UUID
    schedule_code: str
    shift: ShiftType
    operating_date: date
    status: TripStatus
    simulation_mode: str
    actual_departure_at: datetime | None = None
    completed_at: datetime | None = None
    created_at: datetime


class RouteLandmarkOut(BaseModel):
    id: uuid.UUID
    name: str
    landmark_type: str
    direction: str
    latitude: float
    longitude: float
    distance_along_route_m: float
    display_order: int
    is_active: bool


class RouteStopDetailOut(BaseModel):
    stop_id: uuid.UUID
    stop_code: str
    name: str
    stop_sequence: int
    distance_from_start_km: float
    latitude: float
    longitude: float
    is_school_stop: bool


class AdminRouteDetailOut(BaseModel):
    id: uuid.UUID
    route_code: str
    name: str
    direction: RouteDirection
    is_active: bool
    assigned_bus_codes: list[str]
    morning_origin: str
    morning_destination: str
    evening_origin: str
    evening_destination: str
    total_distance_km: float
    depot_to_stop1_km: float
    stops: list[RouteStopDetailOut]
    landmarks: list[RouteLandmarkOut]


class ScheduleFeasibilityWarning(BaseModel):
    route_code: str
    depot_to_stop1_km: float
    scheduled_window_minutes: float
    estimated_minutes_at_35kmh: float
    feasible: bool
    warning_message: str | None = None


class AdminScheduleDetailOut(BaseModel):
    id: uuid.UUID
    schedule_code: str
    shift: ShiftType
    departure_time: time
    is_active: bool
    bus_code: str
    route_code: str
    route_name: str
    total_duration_minutes: float | None = None
    feasibility: ScheduleFeasibilityWarning | None = None
    stops: list[dict[str, Any]]


class OfflineAnalyticsResponse(BaseModel):
    active_model: dict[str, Any] | None = None
    v2_evaluation: dict[str, Any] | None = None
    v1_evaluation: dict[str, Any] | None = None
    source_note: str


class RuntimeMonitoringResponse(BaseModel):
    server_time: datetime
    total_eta_predictions: int
    completed_trip_stops: int
    evaluated_pairs: int
    minimum_sample_threshold: int
    sufficient_data: bool
    runtime_mae_minutes: float | None = None
    runtime_bias_minutes: float | None = None
    method_distribution: dict[str, int]
    freshness_distribution: dict[str, int]
    active_model_version: str | None = None
    recent_comparisons: list[dict[str, Any]]


class OutboxRetryResponse(BaseModel):
    id: uuid.UUID
    event_id: uuid.UUID
    delivery_status: str
    attempt_count: int
    next_attempt_at: datetime
    message: str


class DemoScenarioRequest(BaseModel):
    confirm_override: bool = False
    bus_id: uuid.UUID | None = None


class DemoScenarioResult(BaseModel):
    scenario: str
    description: str
    affected_buses: list[str]
    started_trips: list[uuid.UUID]
    steps_executed: int
    note: str
