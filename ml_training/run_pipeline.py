"""Single reproducible CLI command to run the full Day 4 ML pipeline."""

from __future__ import annotations

import argparse
from pathlib import Path
import sys

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR / "backend") not in sys.path:
    sys.path.insert(0, str(ROOT_DIR / "backend"))
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from app.ml.predictor import OfflineEtaPredictor  # noqa: E402
from ml_training.config import (  # noqa: E402
    ARTIFACTS_DIR,
    DATA_PROCESSED_DIR,
    DATA_RAW_DIR,
    REPORTS_ML_DIR,
    PipelineConfig,
)
from ml_training.evaluation.eda import run_eda  # noqa: E402
from ml_training.evaluation.evaluate_models import evaluate_models  # noqa: E402
from ml_training.feature_engineering.build_features import build_features  # noqa: E402
from ml_training.preprocessing.validate_and_split import (  # noqa: E402
    split_trips_chronologically,
    validate_datasets,
)
from ml_training.simulation.generate_historical import generate_historical_datasets  # noqa: E402
from ml_training.training.train_lgbm import train_lightgbm_model  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description="Run full PS10 Day 4 ML pipeline")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--smoke", action="store_true", help="Run rapid 5-day smoke test")
    parser.add_argument("--version", choices=["v1", "v2"], default="v1")
    parser.add_argument("--raw-dir", type=Path, default=None)
    parser.add_argument("--processed-dir", type=Path, default=None)
    parser.add_argument("--artifacts-dir", type=Path, default=None)
    parser.add_argument("--reports-dir", type=Path, default=None)
    args = parser.parse_args()

    if args.smoke:
        raw_dir = args.raw_dir or (ROOT_DIR / "data" / "smoke" / "raw")
        processed_dir = args.processed_dir or (ROOT_DIR / "data" / "smoke" / "processed")
        artifacts_dir = args.artifacts_dir or (ROOT_DIR / "artifacts" / "smoke_models")
        reports_dir = args.reports_dir or (ROOT_DIR / "reports" / "ml_smoke")
    elif args.version == "v2":
        raw_dir = args.raw_dir or (ROOT_DIR / "data" / "v2" / "raw")
        processed_dir = args.processed_dir or (ROOT_DIR / "data" / "v2" / "processed")
        artifacts_dir = args.artifacts_dir or (ROOT_DIR / "artifacts" / "models_v2")
        reports_dir = args.reports_dir or (ROOT_DIR / "reports" / "ml_v2")
    else:
        raw_dir = args.raw_dir or DATA_RAW_DIR
        processed_dir = args.processed_dir or DATA_PROCESSED_DIR
        artifacts_dir = args.artifacts_dir or ARTIFACTS_DIR
        reports_dir = args.reports_dir or REPORTS_ML_DIR

    cfg = PipelineConfig(
        seed=args.seed,
        operating_days=5 if args.smoke else 50,
        route_version=args.version,
        model_version="v2.0.0-e1.1" if args.version == "v2" else "v1.0.0-day4",
    )

    print("1/7 Generating synthetic historical trips...")
    gen_counts = generate_historical_datasets(cfg, raw_dir)
    print("    Generated:", gen_counts)

    print("2/7 Validating GPS & trip datasets...")
    val_summary = validate_datasets(raw_dir, processed_dir, cfg)
    print("    Validation:", val_summary)

    print("3/7 Running chronological trip split...")
    split_manifest = split_trips_chronologically(raw_dir, processed_dir, cfg)
    print("    Split:", split_manifest["counts"])

    print("4/7 Running EDA & generating charts...")
    run_eda(raw_dir, processed_dir, reports_dir)

    print("5/7 Engineering leakage-safe features & historical baseline...")
    feat_counts = build_features(raw_dir, processed_dir)
    print("    Features:", feat_counts)

    print("6/7 Training LightGBM regressor...")
    meta = train_lightgbm_model(processed_dir, artifacts_dir, cfg)
    print(
        f"    Trained {meta['model_version']} in {meta['training_duration_sec']}s "
        f"(val MAE={meta['val_mae_minutes']} min, best_iter={meta['best_iteration']})"
    )

    print("7/7 Evaluating on held-out test set & verifying artifact predictor...")
    report = evaluate_models(
        raw_dir, processed_dir, artifacts_dir, reports_dir
    )
    predictor = OfflineEtaPredictor(artifacts_dir)
    print("    Artifact predictor verified. Overall:", report["overall"])


if __name__ == "__main__":
    main()
