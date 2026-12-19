"""Automated ML unit, leakage, baseline, and artifact verification tests."""

from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import sys

import numpy as np
import pandas as pd
import pytest

ROOT_DIR = Path(__file__).resolve().parents[2]
if str(ROOT_DIR / "backend") not in sys.path:
    sys.path.insert(0, str(ROOT_DIR / "backend"))
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from app.ml.baseline import (  # noqa: E402
    compute_anchored_eta,
    compute_baseline_remaining_time,
    lookup_segment_stats,
)
from app.ml.feature_contract import (  # noqa: E402
    FEATURE_COLUMNS,
    project_gps_onto_route,
    validate_feature_dict,
)
from app.ml.predictor import OfflineEtaPredictor  # noqa: E402
from ml_training.config import ARTIFACTS_DIR, DATA_PROCESSED_DIR, DATA_RAW_DIR, PipelineConfig  # noqa: E402
from ml_training.preprocessing.validate_and_split import (  # noqa: E402
    split_trips_chronologically,
    validate_datasets,
)
from ml_training.simulation.generate_historical import generate_historical_datasets  # noqa: E402


def test_deterministic_generation_and_validation_on_smoke_fixture(tmp_path: Path) -> None:
    cfg = PipelineConfig(seed=99, operating_days=2)
    dir1 = tmp_path / "run1"
    dir2 = tmp_path / "run2"
    generate_historical_datasets(cfg, dir1)
    generate_historical_datasets(cfg, dir2)

    t1 = pd.read_csv(dir1 / "trips.csv")
    t2 = pd.read_csv(dir2 / "trips.csv")
    assert len(t1) == 20  # 5 buses * 2 days * 2 directions
    pd.testing.assert_frame_equal(t1, t2)

    proc_dir = tmp_path / "proc"
    summary = validate_datasets(dir1, proc_dir, cfg)
    assert summary["accepted_gps_count"] > 0
    manifest = split_trips_chronologically(dir1, proc_dir, cfg)
    assert set(manifest["train_trip_ids"]).isdisjoint(manifest["val_trip_ids"])
    assert set(manifest["train_trip_ids"]).isdisjoint(manifest["test_trip_ids"])


def test_full_500_trip_distribution_and_chronological_split() -> None:
    trips_path = DATA_RAW_DIR / "trips.csv"
    manifest_path = DATA_PROCESSED_DIR / "split_manifest.json"
    if not trips_path.exists() or not manifest_path.exists():
        pytest.skip("Full 500-trip dataset not generated")

    trips_df = pd.read_csv(trips_path)
    assert len(trips_df) == 500
    assert (trips_df.groupby("bus_id").size() == 100).all()
    assert (trips_df["direction"] == "MORNING").sum() == 250
    assert (trips_df["direction"] == "EVENING").sum() == 250

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert manifest["counts"] == {"train": 350, "val": 75, "test": 75, "total": 500}
    b = manifest["boundaries"]
    assert pd.to_datetime(b["train_max_departure"]) <= pd.to_datetime(b["val_min_departure"])
    assert pd.to_datetime(b["val_max_departure"]) <= pd.to_datetime(b["test_min_departure"])


def test_no_future_feature_leakage() -> None:
    forbidden = {
        "actual_arrival",
        "actual_completion",
        "actual_departure",
        "traffic_scenario",
        "trip_id",
        "student_id",
        "email",
    }
    assert set(FEATURE_COLUMNS).isdisjoint(forbidden)

    feat_path = DATA_PROCESSED_DIR / "ml_features.csv"
    if feat_path.exists():
        df = pd.read_csv(feat_path, nrows=1000)
        assert (df["target_remaining_time_seconds"] >= 0).all()
        assert (df["baseline_eta_seconds"] >= 0).all()


def test_route_projection_baseline_and_anchored_eta() -> None:
    waypoints = [(11.00, 76.95), (11.02, 76.95), (11.04, 76.95)]
    cum_m = [0.0, 2226.4, 4452.8]
    seg_idx, prog_m, err_m = project_gps_onto_route(11.01, 76.95, waypoints, cum_m)
    assert seg_idx == 0
    assert 1000.0 < prog_m < 1200.0
    assert err_m < 10.0

    # Missing historical stats -> hierarchical/default fallback, non-negative, no div-by-zero
    speed, dwell = lookup_segment_stats({}, route_code="RT-01", direction="MORNING", segment_idx=0, tod_bucket="MORNING_PEAK")
    assert speed > 0 and dwell >= 0

    rem_sec, _ = compute_baseline_remaining_time(
        route_code="RT-01",
        direction="MORNING",
        tod_bucket="MORNING_PEAK",
        bus_progress_m=prog_m,
        target_stop_distance_m=cum_m[2],
        cumulative_distances_m=cum_m,
        stop_waypoint_indices=[0, 1, 2],
        stats_lookup={},
    )
    assert rem_sec > 0

    obs_t = datetime(2026, 12, 18, 7, 30, tzinfo=timezone.utc)
    eta = compute_anchored_eta(obs_t, 600.0)
    assert eta == obs_t + timedelta(seconds=600.0)


def test_feature_contract_validation_and_artifact_predictor() -> None:
    with pytest.raises(ValueError):
        validate_feature_dict({"remaining_distance_m": 100.0})

    if not (ARTIFACTS_DIR / "metadata.json").exists():
        pytest.skip("Trained artifacts not present")

    predictor = OfflineEtaPredictor(ARTIFACTS_DIR)
    sample = {col: 1.0 for col in FEATURE_COLUMNS}
    sample["remaining_distance_m"] = 2500.0
    sample["current_speed_kmh"] = 30.0
    sample["recent_avg_speed_kmh"] = 28.0
    sample["hist_segment_speed_kmh"] = 30.0
    sample["hist_remaining_segment_time_sec"] = 350.0
    sample["route_code_idx"] = 0
    sample["direction_idx"] = 0

    p1 = predictor.predict_one(sample)
    p2 = predictor.predict_one(sample)
    assert p1 >= 0.0 and p1 == p2

    # Batch prediction matches single prediction
    batch_pred = predictor.predict_batch(pd.DataFrame([sample]))[0]
    assert np.isclose(p1, batch_pred, atol=1e-4)
