from app.models.eta_events import EtaPrediction, EventOutbox, Notification, TripEvent
from app.models.identity import (
    DeviceCredential,
    ParentStudentLink,
    School,
    Student,
    User,
    UserRole,
)
from app.models.ml import ModelVersion, SegmentStatistic
from app.models.privacy import (
    AccessLog,
    DeletionRequest,
    DeletionRequestStatus,
    UserSession,
)
from app.models.transport import (
    Bus,
    Route,
    RouteDirection,
    RouteGeometry,
    RouteStop,
    Schedule,
    ScheduleStop,
    ShiftType,
    Stop,
    StudentAssignment,
)
from app.models.trips import GpsRecord, GpsValidationStatus, Trip, TripStatus, TripStop

__all__ = [
    "AccessLog",
    "Bus",
    "DeletionRequest",
    "DeletionRequestStatus",
    "DeviceCredential",
    "EtaPrediction",
    "EventOutbox",
    "GpsRecord",
    "GpsValidationStatus",
    "ModelVersion",
    "Notification",
    "ParentStudentLink",
    "Route",
    "RouteDirection",
    "RouteGeometry",
    "RouteStop",
    "Schedule",
    "ScheduleStop",
    "School",
    "SegmentStatistic",
    "ShiftType",
    "Stop",
    "Student",
    "StudentAssignment",
    "Trip",
    "TripEvent",
    "TripStatus",
    "TripStop",
    "User",
    "UserRole",
    "UserSession",
]
