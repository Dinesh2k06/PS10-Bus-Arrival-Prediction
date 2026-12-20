import uuid
from datetime import date, datetime, time

from pydantic import BaseModel, Field

from app.models import DeletionRequestStatus, RouteDirection, ShiftType, TripStatus
from app.schemas.eta import StopEtaPrediction
from app.schemas.gps import LatestGpsSnapshot


class BusOut(BaseModel):
    id: uuid.UUID
    bus_code: str
    registration_no: str
    capacity: int
    is_active: bool

    model_config = {"from_attributes": True}


class StopOut(BaseModel):
    id: uuid.UUID
    stop_code: str
    name: str
    latitude: float
    longitude: float
    is_school_stop: bool

    model_config = {"from_attributes": True}


class RouteStopOut(BaseModel):
    stop_sequence: int
    distance_from_start_km: float
    stop: StopOut

    model_config = {"from_attributes": True}


class RouteOut(BaseModel):
    id: uuid.UUID
    route_code: str
    name: str
    direction: RouteDirection
    is_active: bool
    route_stops: list[RouteStopOut] = []

    model_config = {"from_attributes": True}


class ScheduleStopOut(BaseModel):
    id: uuid.UUID
    stop_id: uuid.UUID
    stop_sequence: int
    planned_arrival_time: time
    stop: StopOut

    model_config = {"from_attributes": True}


class ScheduleOut(BaseModel):
    id: uuid.UUID
    schedule_code: str
    shift: ShiftType
    departure_time: time
    is_active: bool
    bus: BusOut
    route: RouteOut
    schedule_stops: list[ScheduleStopOut] = []

    model_config = {"from_attributes": True}


class ScheduleStopUpdateRequest(BaseModel):
    planned_arrival_time: time


class StudentSummaryOut(BaseModel):
    id: uuid.UUID
    student_code: str
    display_name: str
    grade_label: str

    model_config = {"from_attributes": True}


class StudentAssignmentOut(BaseModel):
    id: uuid.UUID
    is_active: bool
    student: StudentSummaryOut
    schedule_id: uuid.UUID
    schedule_code: str
    shift: ShiftType
    bus_code: str
    route_name: str
    stop_name: str
    planned_arrival_time: time | None = None


class AdminSummaryOut(BaseModel):
    buses: int
    routes: int
    stops: int
    schedules: int
    students: int
    assignments: int
    pending_deletion_requests: int


class CsvImportResult(BaseModel):
    routes_created: int
    stops_created: int
    route_stops_created: int
    message: str


class ParentChildOut(BaseModel):
    id: uuid.UUID
    student_code: str
    display_name: str
    grade_label: str
    relationship_type: str


class ParentAssignmentOut(BaseModel):
    assignment_id: uuid.UUID
    student_id: uuid.UUID
    student_name: str
    schedule_id: uuid.UUID
    schedule_code: str
    shift: ShiftType
    departure_time: time
    bus_code: str
    route_code: str
    route_name: str
    stop_code: str
    stop_name: str
    planned_arrival_time: time | None = None


class ActiveTripOut(BaseModel):
    id: uuid.UUID
    bus_id: uuid.UUID
    schedule_id: uuid.UUID
    service_date: date
    status: TripStatus
    simulation_mode: str = "REAL_TIME"
    started_at: datetime | None = None

    model_config = {"from_attributes": True}


class GeoPointOut(BaseModel):
    latitude: float
    longitude: float


class TripStopContextOut(BaseModel):
    stop_id: uuid.UUID
    stop_code: str
    stop_name: str
    stop_sequence: int
    latitude: float
    longitude: float
    scheduled_arrival_at: datetime
    is_assigned_stop: bool = False


class ParentTripContextOut(BaseModel):
    trip_id: uuid.UUID
    bus_id: uuid.UUID
    bus_code: str
    route_code: str
    route_name: str
    shift: ShiftType
    status: TripStatus
    simulation_mode: str = "REAL_TIME"
    geometry: list[GeoPointOut]
    stops: list[TripStopContextOut]
    latest_gps: LatestGpsSnapshot | None = None
    etas: list[StopEtaPrediction] = Field(default_factory=list)
    server_time: datetime | None = None


class DeletionRequestCreate(BaseModel):
    reason: str = Field(min_length=10, max_length=1000)


class DeletionRequestReview(BaseModel):
    status: DeletionRequestStatus
    review_notes: str | None = Field(default=None, max_length=1000)


class DeletionRequestOut(BaseModel):
    id: uuid.UUID
    parent_user_id: uuid.UUID
    status: DeletionRequestStatus
    reason: str
    review_notes: str | None = None
    reviewed_at: datetime | None = None
    created_at: datetime

    model_config = {"from_attributes": True}
