"""Offline/runtime-ready LightGBM ETA predictor using the shared feature contract."""

from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from app.ml.artifact_loader import load_trusted_artifacts
from app.ml.feature_contract import FEATURE_COLUMNS, validate_feature_dict


class OfflineEtaPredictor:
    """Loads saved LightGBM booster + metadata and serves non-negative ETA predictions."""

    def __init__(self, artifact_dir: Path) -> None:
        loaded = load_trusted_artifacts(artifact_dir)
        self.booster = loaded["booster"]
        self.metadata = loaded["metadata"]
        self.feature_schema = loaded["feature_schema"]
        self.segment_stats = loaded["segment_stats"]
        self.uncertainty_ranges = loaded["uncertainty_ranges"]

        saved_cols = self.feature_schema.get("feature_columns", [])
        if saved_cols != FEATURE_COLUMNS:
            raise ValueError(
                f"Feature schema mismatch: artifact={saved_cols} vs contract={FEATURE_COLUMNS}"
            )

    def predict_one(self, feature_row: dict[str, Any]) -> float:
        validate_feature_dict(feature_row)
        df = pd.DataFrame([{col: feature_row[col] for col in FEATURE_COLUMNS}])
        for col in FEATURE_COLUMNS:
            df[col] = df[col].astype(np.float32)
        pred = float(self.booster.predict(df)[0])
        return max(0.0, pred)

    def predict_batch(self, df: pd.DataFrame) -> np.ndarray:
        ordered = df[FEATURE_COLUMNS].astype(np.float32)
        preds = np.asarray(self.booster.predict(ordered), dtype=np.float64)
        return np.maximum(0.0, preds)
