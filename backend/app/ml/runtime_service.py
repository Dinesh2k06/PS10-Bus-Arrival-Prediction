"""Thread-safe runtime ML model service and parity-safe feature builder."""

from __future__ import annotations

import logging
import threading
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import numpy as np
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.config import settings
from app.ml.baseline import compute_baseline_remaining_time
from app.ml.feature_contract import (
    DIRECTION_TO_IDX,
    FEATURE_COLUMNS,
    ROUTE_CODE_TO_IDX,
    project_gps_onto_route,
    time_of_day_bucket,
)
from app.ml.predictor import OfflineEtaPredictor
from app.models.ml import ModelVersion

logger = logging.getLogger(__name__)
IST = ZoneInfo("Asia/Kolkata")
SCHED_TOTAL_SEC = 2100.0


class RuntimeMlService:
    """Thread-safe singleton managing trusted LightGBM artifacts for runtime inference."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._predictor: OfflineEtaPredictor | None = None
        self._initialized = False
        self._load_error: str | None = None

    def initialize(self, artifact_dir: Path | None = None) -> bool:
        target_dir = artifact_dir or Path(settings.ML_ARTIFACTS_DIR)
        with self._lock:
            try:
                predictor = OfflineEtaPredictor(target_dir)
                # Verify categorical encoding & feature schema compatibility
                schema_cats = predictor.feature_schema.get("categorical_encoding", {})
                if schema_cats:
                    if schema_cats.get("route_code_idx") != ROUTE_CODE_TO_IDX:
                        raise ValueError("route_code_idx encoding mismatch")
                    if schema_cats.get("direction_idx") != DIRECTION_TO_IDX:
                        raise ValueError("direction_idx encoding mismatch")
                self._predictor = predictor
                self._initialized = True
                self._load_error = None
                logger.info(
                    "Loaded ML artifacts version=%s from %s",
                    predictor.metadata.get("model_version"),
                    target_dir,
                )
                return True
            except Exception as exc:
                self._predictor = None
                self._initialized = True
                self._load_error = str(exc)
                logger.warning(
                    "ML artifacts unavailable at %s (%s); using baseline fallback",
                    target_dir,
                    exc,
                )
                return False

    def ensure_loaded(self) -> OfflineEtaPredictor | None:
        if not self._initialized:
            self.initialize()
        return self._predictor

    @property
    def is_ready(self) -> bool:
        return self._predictor is not None

    @property
    def model_version(self) -> str | None:
        if self._predictor is None:
            return None
        return self._predictor.metadata.get("model_version")

    @property
    def load_error(self) -> str | None:
        return self._load_error

    @property
    def segment_stats(self) -> dict[str, dict[str, float]]:
        if self._predictor is None:
            return {}
        return self._predictor.segment_stats

    def activate_registered_version(self, db: Session) -> None:
        """Mark the validated model version as active in PostgreSQL."""
        ver = self.model_version
        if not ver:
            return
        mv = db.scalar(select(ModelVersion).where(ModelVersion.version == ver))
        if mv is None:
            return
        db.execute(update(ModelVersion).values(is_active=False))
        mv.is_active = True
        db.commit()


runtime_ml_service = RuntimeMlService()


def build_runtime_feature_row(
    *,
    route_code: str,
    direction: str,
    obs_lat: float,
    obs_lon: float,
    obs_speed_kmh: float,
    recent_speeds_kmh: list[float],
    obs_timestamp: datetime,
    actual_departure: datetime,
    scheduled_departure: datetime,
    target_stop_order: int,
    target_stop_distance_m: float,
    waypoints: list[tuple[float, float]],
    cumulative_distances_m: list[float],
    stop_waypoint_indices: list[int],
    stats_lookup: dict[str, dict[str, float]],
    feature_obs_timestamp: datetime | None = None,
) -> tuple[dict[str, Any], float, float]:
    """Build the 14-feature runtime vector matching offline training transformations.

    In REAL_TIME mode, feature_obs_timestamp == obs_timestamp.
    In DEMONSTRATION mode, feature_obs_timestamp may be mapped to the original
    scheduled operating clock so hour_of_day and tod_bucket stay in-distribution.
    """
    seg_idx, bus_progress_m, _ = project_gps_onto_route(
        obs_lat, obs_lon, waypoints, cumulative_distances_m
    )
    total_route_m = max(1.0, cumulative_distances_m[-1])
    clock_dt = feature_obs_timestamp or obs_timestamp
    local_dt = clock_dt.astimezone(IST)
    tod = time_of_day_bucket(local_dt.hour)

    elapsed_sec = max(0.0, (obs_timestamp - actual_departure).total_seconds())
    expected_elapsed_at_pos = (bus_progress_m / total_route_m) * SCHED_TOTAL_SEC
    obs_from_sched = (obs_timestamp - scheduled_departure).total_seconds()
    sched_dev_sec = obs_from_sched - expected_elapsed_at_pos

    rem_dist_m = max(0.0, target_stop_distance_m - bus_progress_m)
    recent_avg_speed = (
        float(np.mean(recent_speeds_kmh)) if recent_speeds_kmh else float(obs_speed_kmh)
    )

    baseline_sec, hist_seg_speed = compute_baseline_remaining_time(
        route_code=route_code,
        direction=direction,
        tod_bucket=tod,
        bus_progress_m=bus_progress_m,
        target_stop_distance_m=target_stop_distance_m,
        cumulative_distances_m=cumulative_distances_m,
        stop_waypoint_indices=stop_waypoint_indices,
        stats_lookup=stats_lookup,
    )

    rem_stops = max(1, int(target_stop_order) - (seg_idx + 1))

    feature_dict: dict[str, Any] = {
        "remaining_distance_m": float(np.float32(rem_dist_m)),
        "current_speed_kmh": float(np.float32(obs_speed_kmh)),
        "recent_avg_speed_kmh": float(np.float32(recent_avg_speed)),
        "hist_segment_speed_kmh": float(np.float32(hist_seg_speed)),
        "hist_remaining_segment_time_sec": float(np.float32(baseline_sec)),
        "current_segment_idx": int(seg_idx),
        "target_stop_order": int(target_stop_order),
        "remaining_stops": int(rem_stops),
        "elapsed_trip_seconds": float(np.float32(elapsed_sec)),
        "hour_of_day": int(local_dt.hour),
        "day_of_week": int(local_dt.weekday()),
        "schedule_deviation_sec": float(np.float32(sched_dev_sec)),
        "route_code_idx": int(ROUTE_CODE_TO_IDX[route_code]),
        "direction_idx": int(DIRECTION_TO_IDX[direction]),
    }
    # Ensure exact key ordering matches FEATURE_COLUMNS
    ordered = {col: feature_dict[col] for col in FEATURE_COLUMNS}
    return ordered, float(baseline_sec), float(bus_progress_m)
