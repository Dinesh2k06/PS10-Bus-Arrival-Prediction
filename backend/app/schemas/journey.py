import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

PointType = Literal["ORIGIN", "PASSENGER_STOP", "LANDMARK", "DESTINATION"]
PointStatus = Literal["UPCOMING", "PASSED", "ARRIVED", "SKIPPED", "UNKNOWN"]

AssistantStatusCode = Literal[
    "NOT_STARTED",
    "DEPARTED",
    "MOVING_NORMALLY",
    "MOVING_SLOWLY",
    "TEMPORARILY_STOPPED",
    "WAITING_AT_STOP",
    "APPROACHING_ASSIGNED_STOP",
    "ASSIGNED_STOP_ARRIVED",
    "TRIP_COMPLETED",
    "TRIP_CANCELLED",
]

AssistantQuickIntent = Literal[
    "WHERE_IS_MY_BUS",
    "WHEN_WILL_IT_ARRIVE",
    "WHY_IS_IT_LATE",
    "WHEN_SHOULD_I_GET_READY",
    "WHY_IS_LOCATION_NOT_UPDATING",
    "HAS_BUS_ARRIVED",
    "WHAT_IS_NEXT_STOP",
]


class JourneyPointOut(BaseModel):
    point_id: str
    point_type: PointType
    display_name: str
    distance_along_route_m: float
    scheduled_arrival: datetime | None = None
    predicted_arrival: datetime | None = None
    actual_arrival: datetime | None = None
    status: PointStatus
    is_assigned_stop: bool = False


class JourneyAssistantOut(BaseModel):
    status_code: AssistantStatusCode
    message_key: str
    tamil_message_key: str
    message_parameters: dict[str, Any] = Field(default_factory=dict)
    assistant_message: str
    reason_code: str
    updated_at: datetime
    supporting_observations: list[str] = Field(default_factory=list)
    gps_freshness: str
    is_delayed: bool = False
    delay_minutes: float | None = None
    prediction_available: bool = False


class QuickQuestionAnswerOut(BaseModel):
    intent: AssistantQuickIntent
    answer: str
    message_key: str
    tamil_message_key: str
    updated_at: datetime


class JourneySummaryOut(BaseModel):
    trip_id: uuid.UUID
    bus_id: uuid.UUID
    bus_code: str
    route_code: str
    route_name: str
    journey_type: Literal["MORNING_PICKUP", "EVENING_DROPOFF"]
    simulation_mode: str
    trip_status: str
    origin: str
    destination: str
    progress_percent: float
    total_distance_m: float
    distance_travelled_m: float
    current_segment: int
    current_speed_kmh: float | None = None
    recent_avg_speed_kmh: float | None = None
    last_verified_location: dict[str, float] | None = None
    last_gps_timestamp: datetime | None = None
    gps_freshness: str
    assigned_stop_id: uuid.UUID | None = None
    remaining_distance_m: float | None = None
    stops_before_assigned_stop: int | None = None
    next_stop: str | None = None
    last_verified_stop: str | None = None
    last_passed_landmark: str | None = None
    next_landmark: str | None = None
    prediction_revision: str


class SmartJourneyResponse(BaseModel):
    journey: JourneySummaryOut
    route_points: list[JourneyPointOut]
    assistant: JourneyAssistantOut
    server_time: datetime
