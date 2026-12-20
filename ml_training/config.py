"""Central configuration for the Day 4 offline ML training pipeline."""

from dataclasses import dataclass
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
DATA_RAW_DIR = ROOT_DIR / "data" / "raw"
DATA_PROCESSED_DIR = ROOT_DIR / "data" / "processed"
DATA_FIXTURES_DIR = ROOT_DIR / "data" / "fixtures"
ARTIFACTS_DIR = ROOT_DIR / "artifacts" / "models"
REPORTS_ML_DIR = ROOT_DIR / "reports" / "ml"


@dataclass(frozen=True)
class PipelineConfig:
    seed: int = 42
    num_buses: int = 5
    operating_days: int = 50
    route_version: str = "v1"
    train_trips: int = 350
    val_trips: int = 75
    test_trips: int = 75

    # Traffic scenario distribution (synthetic assumptions)
    prob_normal: float = 0.50
    prob_moderate: float = 0.30
    prob_heavy: float = 0.20

    # Stop dwell & departure delay ranges (synthetic)
    dwell_min_sec: float = 30.0
    dwell_max_sec: float = 120.0
    departure_delay_min_sec: float = 0.0
    departure_delay_max_sec: float = 600.0  # 0-10 minutes

    # GPS simulation imperfections
    gps_interval_sec: float = 10.0
    gps_noise_deg: float = 0.00012  # ~13m Gaussian jitter
    missing_obs_prob: float = 0.04
    outage_prob_per_trip: float = 0.25
    outage_min_sec: float = 40.0
    outage_max_sec: float = 240.0
    late_obs_prob: float = 0.05
    duplicate_obs_prob: float = 0.02
    invalid_obs_prob: float = 0.015

    # Validation thresholds (aligned with Day 3 backend/app/core/config.py)
    max_speed_kmh: float = 110.0
    max_jump_speed_kmh: float = 140.0
    future_tolerance_sec: float = 30.0

    # LightGBM training defaults
    model_version: str = "v1.0.0-day4"
