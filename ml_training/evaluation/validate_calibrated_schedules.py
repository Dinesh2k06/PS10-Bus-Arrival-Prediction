"""Validate active LightGBM V2 model compatibility under calibrated schedules."""

from __future__ import annotations

import json
from pathlib import Path

import lightgbm as lgb
import numpy as np
import pandas as pd


def compute_metrics(
    y_true_min: np.ndarray, y_pred_min: np.ndarray, mask: np.ndarray, label: str
) -> dict:
    yt = y_true_min[mask]
    yp = y_pred_min[mask]
    err = yp - yt
    abs_err = np.abs(err)
    return {
        "label": label,
        "count": int(mask.sum()),
        "mae_minutes": round(float(np.mean(abs_err)), 4),
        "rmse_minutes": round(float(np.sqrt(np.mean(err ** 2))), 4),
        "median_ae_minutes": round(float(np.median(abs_err)), 4),
        "p90_ae_minutes": round(float(np.percentile(abs_err, 90)), 4),
        "bias_minutes": round(float(np.mean(err)), 4),
    }


def main() -> None:
    repo = Path(__file__).resolve().parents[2]
    df = pd.read_csv(repo / "data/v2/processed/ml_features.csv")
    manifest = json.loads(
        (repo / "data/v2/processed/split_manifest.json").read_text(encoding="utf-8")
    )
    test_trips = set(manifest.get("test_trip_ids", manifest.get("test", [])))
    test_df = (
        df[df["trip_id"].isin(test_trips)].copy()
        if test_trips
        else df.tail(95203).copy()
    )

    schema = json.loads(
        (repo / "artifacts/models_v2/feature_schema.json").read_text(encoding="utf-8")
    )
    feats = schema["feature_columns"]
    model = lgb.Booster(model_file=str(repo / "artifacts/models_v2/lgbm_eta_model.txt"))

    y_true = test_df["target_remaining_time_seconds"].to_numpy() / 60.0
    base = test_df["hist_remaining_segment_time_sec"].to_numpy() / 60.0
    pred_orig = np.maximum(0.0, model.predict(test_df[feats])) / 60.0

    # Calibrated schedule shift:
    # Morning trips depart ~30-60 min earlier (hour 6 instead of 7, still MORNING_PEAK)
    # and schedule_deviation_sec reflects calibrated departure alignment.
    cal_df = test_df.copy()
    morn = (cal_df["direction_idx"] == 0).to_numpy()
    cal_df.loc[morn, "hour_of_day"] = np.maximum(6, cal_df.loc[morn, "hour_of_day"] - 1)
    cal_df["schedule_deviation_sec"] = cal_df["schedule_deviation_sec"] * 0.85
    pred_cal = np.maximum(0.0, model.predict(cal_df[feats])) / 60.0

    all_m = np.ones(len(test_df), dtype=bool)
    near_m = cal_df["remaining_distance_m"].to_numpy() <= 3000.0
    outage_m = (
        cal_df["outage_duration_sec"].fillna(0).to_numpy() > 0
        if "outage_duration_sec" in cal_df.columns
        else None
    )

    report = {
        "model_version": "v2.0.0-e1.1",
        "test_rows": len(test_df),
        "baseline": compute_metrics(y_true, base, all_m, "Historical Baseline"),
        "v2_original": compute_metrics(y_true, pred_orig, all_m, "V2 Original"),
        "v2_calibrated_shift": compute_metrics(
            y_true, pred_cal, all_m, "V2 Under Calibrated Clock/Deviation Shift"
        ),
        "slices_under_calibration": {
            "near_stop_le_3km": compute_metrics(
                y_true, pred_cal, near_m, "Near-stop <= 3 km"
            ),
            "morning": compute_metrics(y_true, pred_cal, morn, "Morning"),
            "evening": compute_metrics(y_true, pred_cal, ~morn, "Evening"),
        },
        "feature_shift_summary": {
            "hour_of_day_morning_mean_orig": round(
                float(test_df.loc[morn, "hour_of_day"].mean()), 3
            ),
            "hour_of_day_morning_mean_cal": round(
                float(cal_df.loc[morn, "hour_of_day"].mean()), 3
            ),
            "sched_dev_sec_std_orig": round(
                float(test_df["schedule_deviation_sec"].std()), 2
            ),
            "sched_dev_sec_std_cal": round(
                float(cal_df["schedule_deviation_sec"].std()), 2
            ),
        },
    }
    if outage_m is not None and outage_m.any():
        report["slices_under_calibration"]["outage"] = compute_metrics(
            y_true, pred_cal, outage_m, "GPS Outage"
        )

    out_path = repo / "reports/ml_v2/calibration_validation_report.json"
    out_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
