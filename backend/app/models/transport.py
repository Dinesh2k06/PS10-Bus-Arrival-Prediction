import enum
import uuid
from datetime import time

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    Enum,
    Float,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    Time,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.base import TimestampMixin, UUIDPrimaryKeyMixin


class RouteDirection(str, enum.Enum):
    MORNING_PICKUP = "MORNING_PICKUP"
    EVENING_DROPOFF = "EVENING_DROPOFF"


class ShiftType(str, enum.Enum):
    MORNING = "MORNING"
    EVENING = "EVENING"


class Bus(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "buses"
    __table_args__ = (
        UniqueConstraint("school_id", "bus_code", name="uq_buses_school_code"),
        UniqueConstraint("id", "school_id", name="uq_buses_id_school"),
    )

    school_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("schools.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    bus_code: Mapped[str] = mapped_column(String(32), nullable=False)
    registration_no: Mapped[str] = mapped_column(String(32), nullable=False)
    capacity: Mapped[int] = mapped_column(Integer, default=40, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class Route(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "routes"
    __table_args__ = (
        UniqueConstraint("school_id", "route_code", name="uq_routes_school_code"),
        UniqueConstraint("id", "school_id", name="uq_routes_id_school"),
    )

    school_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("schools.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    route_code: Mapped[str] = mapped_column(String(32), nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    direction: Mapped[RouteDirection] = mapped_column(
        Enum(RouteDirection, name="route_direction"), nullable=False
    )
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    route_stops: Mapped[list["RouteStop"]] = relationship(
        "RouteStop", back_populates="route", order_by="RouteStop.stop_sequence", cascade="all, delete-orphan"
    )
    geometry_points: Mapped[list["RouteGeometry"]] = relationship(
        "RouteGeometry", back_populates="route", order_by="RouteGeometry.point_sequence", cascade="all, delete-orphan"
    )


class Stop(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "stops"
    __table_args__ = (
        UniqueConstraint("school_id", "stop_code", name="uq_stops_school_code"),
        UniqueConstraint("id", "school_id", name="uq_stops_id_school"),
        CheckConstraint("latitude >= -90 AND latitude <= 90", name="ck_stops_lat_range"),
        CheckConstraint("longitude >= -180 AND longitude <= 180", name="ck_stops_lon_range"),
    )

    school_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("schools.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    stop_code: Mapped[str] = mapped_column(String(32), nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    latitude: Mapped[float] = mapped_column(Float, nullable=False)
    longitude: Mapped[float] = mapped_column(Float, nullable=False)
    is_school_stop: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)


class RouteStop(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "route_stops"
    __table_args__ = (
        UniqueConstraint("route_id", "stop_sequence", name="uq_route_stops_seq"),
        UniqueConstraint("route_id", "stop_id", name="uq_route_stops_stop"),
        CheckConstraint("stop_sequence > 0", name="ck_route_stops_seq_pos"),
        CheckConstraint("distance_from_start_km >= 0", name="ck_route_stops_dist_nonneg"),
    )

    route_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("routes.id", ondelete="CASCADE"), nullable=False, index=True
    )
    stop_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("stops.id", ondelete="RESTRICT"), nullable=False
    )
    stop_sequence: Mapped[int] = mapped_column(Integer, nullable=False)
    distance_from_start_km: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)

    route: Mapped["Route"] = relationship("Route", back_populates="route_stops")
    stop: Mapped["Stop"] = relationship("Stop")


class RouteGeometry(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "route_geometry"
    __table_args__ = (
        UniqueConstraint("route_id", "point_sequence", name="uq_route_geometry_seq"),
        CheckConstraint("point_sequence >= 0", name="ck_route_geometry_seq_nonneg"),
    )

    route_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("routes.id", ondelete="CASCADE"), nullable=False, index=True
    )
    point_sequence: Mapped[int] = mapped_column(Integer, nullable=False)
    latitude: Mapped[float] = mapped_column(Float, nullable=False)
    longitude: Mapped[float] = mapped_column(Float, nullable=False)

    route: Mapped["Route"] = relationship("Route", back_populates="geometry_points")


class Schedule(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "schedules"
    __table_args__ = (
        UniqueConstraint("school_id", "schedule_code", name="uq_schedules_school_code"),
        UniqueConstraint("id", "school_id", name="uq_schedules_id_school"),
        ForeignKeyConstraint(
            ["bus_id", "school_id"],
            ["buses.id", "buses.school_id"],
            ondelete="RESTRICT",
            name="fk_schedules_bus_school",
        ),
        ForeignKeyConstraint(
            ["route_id", "school_id"],
            ["routes.id", "routes.school_id"],
            ondelete="RESTRICT",
            name="fk_schedules_route_school",
        ),
    )

    school_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("schools.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    bus_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False, index=True)
    route_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False, index=True)
    schedule_code: Mapped[str] = mapped_column(String(32), nullable=False)
    shift: Mapped[ShiftType] = mapped_column(Enum(ShiftType, name="shift_type"), nullable=False)
    departure_time: Mapped[time] = mapped_column(Time, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    bus: Mapped["Bus"] = relationship("Bus")
    route: Mapped["Route"] = relationship("Route", overlaps="bus")
    schedule_stops: Mapped[list["ScheduleStop"]] = relationship(
        "ScheduleStop",
        back_populates="schedule",
        order_by="ScheduleStop.stop_sequence",
        cascade="all, delete-orphan",
    )


class ScheduleStop(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "schedule_stops"
    __table_args__ = (
        UniqueConstraint("schedule_id", "stop_sequence", name="uq_schedule_stops_seq"),
        UniqueConstraint("schedule_id", "stop_id", name="uq_schedule_stops_stop"),
        CheckConstraint("stop_sequence > 0", name="ck_schedule_stops_seq_pos"),
    )

    schedule_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("schedules.id", ondelete="CASCADE"), nullable=False, index=True
    )
    stop_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("stops.id", ondelete="RESTRICT"), nullable=False
    )
    stop_sequence: Mapped[int] = mapped_column(Integer, nullable=False)
    planned_arrival_time: Mapped[time] = mapped_column(Time, nullable=False)

    schedule: Mapped["Schedule"] = relationship("Schedule", back_populates="schedule_stops")
    stop: Mapped["Stop"] = relationship("Stop")


class StudentAssignment(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "student_assignments"
    __table_args__ = (
        UniqueConstraint("student_id", "schedule_id", name="uq_student_schedule_assignment"),
        ForeignKeyConstraint(
            ["student_id", "school_id"],
            ["students.id", "students.school_id"],
            ondelete="CASCADE",
            name="fk_sa_student_school",
        ),
        ForeignKeyConstraint(
            ["schedule_id", "school_id"],
            ["schedules.id", "schedules.school_id"],
            ondelete="CASCADE",
            name="fk_sa_schedule_school",
        ),
        ForeignKeyConstraint(
            ["stop_id", "school_id"],
            ["stops.id", "stops.school_id"],
            ondelete="RESTRICT",
            name="fk_sa_stop_school",
        ),
        Index("ix_sa_school_student", "school_id", "student_id"),
    )

    school_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("schools.id", ondelete="RESTRICT"), nullable=False
    )
    student_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    schedule_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    stop_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    student: Mapped["Student"] = relationship("Student")
    schedule: Mapped["Schedule"] = relationship("Schedule", overlaps="student")
    stop: Mapped["Stop"] = relationship("Stop", overlaps="schedule,student")


class RouteLandmark(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "route_landmarks"
    __table_args__ = (
        UniqueConstraint(
            "route_id", "direction", "display_order", name="uq_route_landmarks_order"
        ),
        Index("ix_route_landmarks_route_dir", "route_id", "direction"),
    )

    school_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("schools.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    route_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("routes.id", ondelete="CASCADE"),
        nullable=False,
    )
    direction: Mapped[str] = mapped_column(String(16), default="BOTH", nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    landmark_type: Mapped[str] = mapped_column(String(32), nullable=False)
    latitude: Mapped[float] = mapped_column(Float, nullable=False)
    longitude: Mapped[float] = mapped_column(Float, nullable=False)
    distance_along_route_m: Mapped[float] = mapped_column(Float, nullable=False)
    display_order: Mapped[int] = mapped_column(Integer, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class ScheduleCalibrationAudit(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "schedule_calibration_audits"
    __table_args__ = (
        Index("ix_sca_school_schedule", "school_id", "schedule_id"),
    )

    school_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("schools.id", ondelete="RESTRICT"),
        nullable=False,
    )
    schedule_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("schedules.id", ondelete="CASCADE"),
        nullable=False,
    )
    applied_by_user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    previous_departure_time: Mapped[time] = mapped_column(Time, nullable=False)
    new_departure_time: Mapped[time] = mapped_column(Time, nullable=False)
    previous_stops_snapshot: Mapped[list[dict]] = mapped_column(JSON, nullable=False)
    new_stops_snapshot: Mapped[list[dict]] = mapped_column(JSON, nullable=False)
    calibration_params: Mapped[dict] = mapped_column(JSON, nullable=False)
