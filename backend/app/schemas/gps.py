import uuid
from datetime import datetime

from pydantic import BaseModel, Field

from app.models import GpsValidationStatus
from app.services.geo import GpsFreshness


class GpsIngestRequest(BaseModel):
    bus_id: uuid.UUID
    trip_id: uuid.UUID
    latitude: float
    longitude: float
    speed_kmh: float
    timestamp: datetime
    sequence_number: int = Field(ge=0)


class GpsIngestResponse(BaseModel):
    status: str  # ACCEPTED | QUARANTINED | DUPLICATE_IGNORED
    record_id: uuid.UUID | None = None
    validation_status: GpsValidationStatus | None = None
    rejection_reason: str | None = None
    cache_updated: bool = False


class LatestGpsSnapshot(BaseModel):
    bus_id: uuid.UUID
    trip_id: uuid.UUID
    latitude: float
    longitude: float
    speed_kmh: float
    recorded_at: datetime
    received_at: datetime
    sequence_number: int
    freshness: GpsFreshness
    age_seconds: float | None = None
    eta_text: str = "Prediction not available yet."


class GpsRecordOut(BaseModel):
    id: uuid.UUID
    trip_id: uuid.UUID
    bus_id: uuid.UUID
    sequence_number: int
    latitude: float
    longitude: float
    speed_kmh: float
    recorded_at: datetime
    received_at: datetime
    validation_status: GpsValidationStatus
    rejection_reason: str | None = None

    model_config = {"from_attributes": True}
