"""Train LightGBM LGBMRegressor for remaining travel time and save trusted artifacts."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import platform
import shutil
import sys
import time

import joblib
import lightgbm as lgb
import numpy as np
import pandas as pd
import sklearn

ROOT_DIR = Path(__file__).resolve().parents[2]
if str(ROOT_DIR / "backend") not in sys.path:
    sys.path.insert(0, str(ROOT_DIR / "backend"))
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from app.ml.artifact_loader import sha256_file  # noqa: E402
from app.ml.feature_contract import (  # noqa: E402
    CATEGORICAL_FEATURES,
    DIRECTION_TO_IDX,
    FEATURE_COLUMNS,
    ROUTE_CODE_TO_IDX,
)
from ml_training.config import ARTIFACTS_DIR, DATA_PROCESSED_DIR, PipelineConfig  # noqa: E402


def train_lightgbm_model(
    processed_dir: Path,
    artifacts_dir: Path,
    cfg: PipelineConfig,
) -> dict:
    """Train LightGBM with validation early stopping and save artifacts."""
    artifacts_dir.mkdir(parents=True, exist_ok=True)
    feat_df = pd.read_csv(processed_dir / "ml_features.csv")

    train_df = feat_df[feat_df["split"] == "train"].copy()
    val_df = feat_df[feat_df["split"] == "val"].copy()
    test_df = feat_df[feat_df["split"] == "test"].copy()

    X_train = train_df[FEATURE_COLUMNS].astype(np.float32)
    y_train = train_df["target_remaining_time_seconds"].astype(np.float32)
    X_val = val_df[FEATURE_COLUMNS].astype(np.float32)
    y_val = val_df["target_remaining_time_seconds"].astype(np.float32)

    candidates = [
        {
            "n_estimators": 800,
            "learning_rate": 0.05,
            "num_leaves": 31,
            "max_depth": 7,
            "min_child_samples": 40,
            "subsample": 0.85,
            "colsample_bytree": 0.85,
            "reg_alpha": 0.1,
            "reg_lambda": 1.0,
        },
        {
            "n_estimators": 1000,
            "learning_rate": 0.03,
            "num_leaves": 45,
            "max_depth": 8,
            "min_child_samples": 30,
            "subsample": 0.85,
            "colsample_bytree": 0.90,
            "reg_alpha": 0.2,
            "reg_lambda": 1.5,
        },
        {
            "n_estimators": 800,
            "learning_rate": 0.04,
            "num_leaves": 24,
            "max_depth": 6,
            "min_child_samples": 50,
            "subsample": 0.80,
            "colsample_bytree": 0.80,
            "reg_alpha": 0.5,
            "reg_lambda": 2.0,
        },
    ]

    t_start = time.perf_counter()
    best_model: lgb.LGBMRegressor | None = None
    best_params: dict | None = None
    best_val_mae_sec = float("inf")

    for params in candidates:
        model = lgb.LGBMRegressor(
            objective="regression_l1",
            random_state=cfg.seed,
            n_jobs=2,
            verbose=-1,
            **params,
        )
        model.fit(
            X_train,
            y_train,
            eval_set=[(X_val, y_val)],
            eval_metric="mae",
            categorical_feature=CATEGORICAL_FEATURES,
            callbacks=[lgb.early_stopping(stopping_rounds=50, verbose=False)],
        )
        val_preds = np.maximum(0.0, model.predict(X_val))
        val_mae_sec = float(np.mean(np.abs(y_val.to_numpy() - val_preds)))
        if val_mae_sec < best_val_mae_sec:
            best_val_mae_sec = val_mae_sec
            best_model = model
            best_params = params

    train_duration_sec = round(time.perf_counter() - t_start, 2)
    assert best_model is not None and best_params is not None

    # Save native LightGBM model + Joblib wrapper
    model_txt_path = artifacts_dir / "lgbm_eta_model.txt"
    best_model.booster_.save_model(str(model_txt_path))
    model_joblib_path = artifacts_dir / "lgbm_eta_model.joblib"
    joblib.dump(best_model, model_joblib_path)

    # Save ordered feature schema
    schema_path = artifacts_dir / "feature_schema.json"
    schema_payload = {
        "feature_columns": FEATURE_COLUMNS,
        "categorical_features": CATEGORICAL_FEATURES,
        "route_code_to_idx": ROUTE_CODE_TO_IDX,
        "direction_to_idx": DIRECTION_TO_IDX,
        "target_column": "target_remaining_time_seconds",
    }
    schema_path.write_text(json.dumps(schema_payload, indent=2), encoding="utf-8")

    # Copy train-only segment statistics into artifacts
    stats_dest = artifacts_dir / "segment_statistics.json"
    shutil.copy2(processed_dir / "segment_statistics.json", stats_dest)

    split_manifest = json.loads(
        (processed_dir / "split_manifest.json").read_text(encoding="utf-8")
    )

    metadata = {
        "model_version": cfg.model_version,
        "dataset_version": cfg.route_version,
        "route_config_version": cfg.route_version,
        "trained_at": datetime.now(timezone.utc).isoformat(),
        "random_seed": cfg.seed,
        "training_duration_sec": train_duration_sec,
        "row_counts": {
            "train": int(len(train_df)),
            "val": int(len(val_df)),
            "test": int(len(test_df)),
        },
        "num_features": len(FEATURE_COLUMNS),
        "hyperparameters": best_params,
        "best_iteration": int(best_model.best_iteration_ or best_params["n_estimators"]),
        "val_mae_minutes": round(best_val_mae_sec / 60.0, 4),
        "split_counts": split_manifest["counts"],
        "dependency_versions": {
            "python": platform.python_version(),
            "numpy": np.__version__,
            "pandas": pd.__version__,
            "scikit_learn": sklearn.__version__,
            "lightgbm": lgb.__version__,
            "joblib": joblib.__version__,
        },
        "checksums": {
            "lgbm_eta_model.txt": sha256_file(model_txt_path),
            "lgbm_eta_model.joblib": sha256_file(model_joblib_path),
            "feature_schema.json": sha256_file(schema_path),
            "segment_statistics.json": sha256_file(stats_dest),
        },
    }
    (artifacts_dir / "metadata.json").write_text(
        json.dumps(metadata, indent=2), encoding="utf-8"
    )
    return metadata


def main() -> None:
    parser = argparse.ArgumentParser(description="Train LightGBM ETA model")
    parser.add_argument("--processed-dir", type=Path, default=DATA_PROCESSED_DIR)
    parser.add_argument("--artifacts-dir", type=Path, default=ARTIFACTS_DIR)
    args = parser.parse_args()

    meta = train_lightgbm_model(args.processed_dir, args.artifacts_dir, PipelineConfig())
    print("Training complete:", json.dumps(meta, indent=2))


if __name__ == "__main__":
    main()
