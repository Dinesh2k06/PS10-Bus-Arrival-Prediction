import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel

ConfidenceLevel = Literal["HIGH", "MEDIUM", "LOW", "UNAVAILABLE"]
PredictionMethod = Literal[
    "LIGHTGBM",
    "HISTORICAL_FALLBACK",
    "LOW_CONFIDENCE_FALLBACK",
    "UNAVAILABLE",
]
StopLifecycleStatus = Literal[
    "UPCOMING",
    "APPROACHING",
    "ARRIVED_CONFIRMED",
    "PASSED_UNCONFIRMED",
]


class StopEtaPrediction(BaseModel):
    bus_id: uuid.UUID
    trip_id: uuid.UUID
    stop_id: uuid.UUID
    stop_name: str | None = None
    stop_order: int | None = None
    scheduled_arrival: datetime | None = None
    predicted_arrival: datetime | None = None
    remaining_time_seconds: float | None = None
    observation_timestamp: datetime | None = None
    prediction_timestamp: datetime
    gps_age_seconds: float | None = None
    data_freshness: str
    prediction_method: PredictionMethod
    model_version: str | None = None
    confidence: ConfidenceLevel
    delay_minutes: float | None = None
    delay_flag: bool | None = None
    is_estimate: bool = False
    is_approximate: bool = False
    awaiting_confirmation: bool = False
    arrived: bool = False
    actual_arrival: datetime | None = None
    event_id: uuid.UUID | None = None
    stop_lifecycle_status: StopLifecycleStatus = "UPCOMING"
    eta_eligible: bool = True
    passed_without_confirmation: bool = False
    reconciled_from_gps_outage: bool = False
    state_revision: int = 0


class NotificationOut(BaseModel):
    id: uuid.UUID
    event_id: uuid.UUID
    trip_id: uuid.UUID
    stop_id: uuid.UUID | None = None
    notification_type: str
    message: str
    student_ids: list[str] | None = None
    student_names: list[str] | None = None
    bus_code: str | None = None
    direction: str | None = None
    stop_name: str | None = None
    expected_arrival: datetime | None = None
    delay_minutes: float | None = None
    read_at: datetime | None = None
    delivery_status: str
    created_at: datetime


class NotificationListResponse(BaseModel):
    items: list[NotificationOut]
    total: int
    unread_count: int


class UnreadCountResponse(BaseModel):
    unread_count: int


class AdminEventSummary(BaseModel):
    id: uuid.UUID
    logical_event_id: str
    trip_id: uuid.UUID
    stop_id: uuid.UUID | None = None
    event_type: str
    event_timestamp: datetime
    created_at: datetime


class AdminOutboxSummary(BaseModel):
    id: uuid.UUID
    event_id: uuid.UUID
    delivery_status: str
    attempt_count: int
    next_attempt_at: datetime
    last_error: str | None = None
    processed_at: datetime | None = None
