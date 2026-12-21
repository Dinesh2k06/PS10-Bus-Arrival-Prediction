import enum
import uuid
from datetime import date, datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    Enum,
    Float,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.base import TimestampMixin, UUIDPrimaryKeyMixin, utc_now


class TripStatus(str, enum.Enum):
    SCHEDULED = "SCHEDULED"
    ACTIVE = "ACTIVE"
    COMPLETED = "COMPLETED"
    CANCELLED = "CANCELLED"


class GpsValidationStatus(str, enum.Enum):
    ACCEPTED = "ACCEPTED"
    REJECTED = "REJECTED"
    QUARANTINED = "QUARANTINED"


class Trip(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "trips"
    __table_args__ = (
        UniqueConstraint("id", "bus_id", "school_id", name="uq_trips_id_bus_school"),
        ForeignKeyConstraint(
            ["bus_id", "school_id"],
            ["buses.id", "buses.school_id"],
            ondelete="RESTRICT",
            name="fk_trips_bus_school",
        ),
        ForeignKeyConstraint(
            ["schedule_id", "school_id"],
            ["schedules.id", "schedules.school_id"],
            ondelete="RESTRICT",
            name="fk_trips_schedule_school",
        ),
        Index(
            "ix_trips_one_active_per_bus",
            "bus_id",
            unique=True,
            postgresql_where=text("status = 'ACTIVE'"),
        ),
        Index("ix_trips_school_date_status", "school_id", "service_date", "status"),
    )

    school_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("schools.id", ondelete="RESTRICT"), nullable=False
    )
    bus_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    schedule_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    service_date: Mapped[date] = mapped_column(Date, nullable=False)
    status: Mapped[TripStatus] = mapped_column(
        Enum(TripStatus, name="trip_status"), default=TripStatus.SCHEDULED, nullable=False
    )
    simulation_mode: Mapped[str] = mapped_column(
        String(24), default="REAL_TIME", server_default="REAL_TIME", nullable=False
    )
    effective_departure_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    trip_stops: Mapped[list["TripStop"]] = relationship(
        "TripStop", back_populates="trip", order_by="TripStop.stop_sequence", cascade="all, delete-orphan"
    )


class TripStop(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "trip_stops"
    __table_args__ = (
        UniqueConstraint("trip_id", "stop_sequence", name="uq_trip_stops_seq"),
        UniqueConstraint("trip_id", "stop_id", name="uq_trip_stops_stop"),
        CheckConstraint("stop_sequence > 0", name="ck_trip_stops_seq_pos"),
    )

    trip_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("trips.id", ondelete="CASCADE"), nullable=False, index=True
    )
    stop_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("stops.id", ondelete="RESTRICT"), nullable=False
    )
    stop_sequence: Mapped[int] = mapped_column(Integer, nullable=False)
    scheduled_arrival_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    actual_arrival_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    lifecycle_status: Mapped[str] = mapped_column(
        String(24), default="UPCOMING", server_default="UPCOMING", nullable=False
    )
    passed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    reconciled_from_gps_outage: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default="false", nullable=False
    )

    trip: Mapped["Trip"] = relationship("Trip", back_populates="trip_stops")


class GpsRecord(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "gps_records"
    __table_args__ = (
        UniqueConstraint("trip_id", "sequence_number", name="uq_gps_records_trip_seq"),
        ForeignKeyConstraint(
            ["trip_id", "bus_id", "school_id"],
            ["trips.id", "trips.bus_id", "trips.school_id"],
            ondelete="CASCADE",
            name="fk_gps_records_trip_bus_school",
        ),
        CheckConstraint("sequence_number >= 0", name="ck_gps_records_seq_nonneg"),
        Index(
            "ix_gps_records_trip_status_recorded",
            "trip_id",
            "validation_status",
            "recorded_at",
        ),
        Index("ix_gps_records_school_received", "school_id", "received_at"),
    )

    school_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("schools.id", ondelete="RESTRICT"), nullable=False
    )
    bus_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    trip_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    sequence_number: Mapped[int] = mapped_column(Integer, nullable=False)
    latitude: Mapped[float] = mapped_column(Float, nullable=False)
    longitude: Mapped[float] = mapped_column(Float, nullable=False)
    speed_kmh: Mapped[float] = mapped_column(Float, nullable=False)
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    received_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utc_now,
        server_default=func.now(),
        nullable=False,
    )
    validation_status: Mapped[GpsValidationStatus] = mapped_column(
        Enum(GpsValidationStatus, name="gps_validation_status"),
        nullable=False,
    )
    rejection_reason: Mapped[str | None] = mapped_column(String(255), nullable=True)
