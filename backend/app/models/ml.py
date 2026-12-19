import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Index, Integer, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.models.base import TimestampMixin, UUIDPrimaryKeyMixin


class SegmentStatistic(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "segment_statistics"
    __table_args__ = (
        UniqueConstraint(
            "route_id",
            "from_stop_id",
            "to_stop_id",
            "direction",
            "tod_bucket",
            "model_version",
            name="uq_segment_stats_key",
        ),
        Index("ix_segment_stats_route_dir", "route_id", "direction"),
    )

    route_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("routes.id", ondelete="CASCADE"), nullable=False
    )
    from_stop_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("stops.id", ondelete="CASCADE"), nullable=False
    )
    to_stop_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("stops.id", ondelete="CASCADE"), nullable=False
    )
    direction: Mapped[str] = mapped_column(String(16), nullable=False)
    tod_bucket: Mapped[str] = mapped_column(String(24), nullable=False)
    avg_speed_kmh: Mapped[float] = mapped_column(Float, nullable=False)
    median_speed_kmh: Mapped[float] = mapped_column(Float, nullable=False)
    median_travel_time_sec: Mapped[float] = mapped_column(Float, nullable=False)
    median_dwell_sec: Mapped[float] = mapped_column(Float, nullable=False)
    sample_count: Mapped[int] = mapped_column(Integer, nullable=False)
    model_version: Mapped[str] = mapped_column(String(64), nullable=False)


class ModelVersion(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "model_versions"

    version: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    algorithm: Mapped[str] = mapped_column(String(64), default="LightGBM", nullable=False)
    artifact_path: Mapped[str] = mapped_column(String(255), nullable=False)
    artifact_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    val_mae_min: Mapped[float] = mapped_column(Float, nullable=False)
    test_mae_min: Mapped[float] = mapped_column(Float, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    trained_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
