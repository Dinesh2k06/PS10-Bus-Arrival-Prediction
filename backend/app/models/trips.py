import enum
import uuid
from datetime import date, datetime

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    Enum,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.base import TimestampMixin, UUIDPrimaryKeyMixin


class TripStatus(str, enum.Enum):
    SCHEDULED = "SCHEDULED"
    ACTIVE = "ACTIVE"
    COMPLETED = "COMPLETED"
    CANCELLED = "CANCELLED"


class Trip(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "trips"
    __table_args__ = (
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

    trip: Mapped["Trip"] = relationship("Trip", back_populates="trip_stops")
