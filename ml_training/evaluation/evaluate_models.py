"""Evaluate Baseline vs LightGBM on held-out test trips, plus GPS outage & uncertainty ranges."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

ROOT_DIR = Path(__file__).resolve().parents[2]
if str(ROOT_DIR / "backend") not in sys.path:
    sys.path.insert(0, str(ROOT_DIR / "backend"))
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from app.ml.baseline import compute_anchored_eta, compute_baseline_remaining_time  # noqa: E402
from app.ml.feature_contract import (  # noqa: E402
    FEATURE_COLUMNS,
    project_gps_onto_route,
    time_of_day_bucket,
)
from app.ml.predictor import OfflineEtaPredictor  # noqa: E402
from ml_training.config import (  # noqa: E402
    ARTIFACTS_DIR,
    DATA_PROCESSED_DIR,
    DATA_RAW_DIR,
    REPORTS_ML_DIR,
)
from ml_training.feature_engineering.build_features import _build_route_geom_lookup  # noqa: E402


def _compute_metrics(y_true_sec: np.ndarray, y_pred_sec: np.ndarray) -> dict[str, float]:
    err_min = (y_pred_sec - y_true_sec) / 60.0
    abs_err_min = np.abs(err_min)
    return {
        "mae_min": round(float(np.mean(abs_err_min)), 4),
        "rmse_min": round(float(np.sqrt(np.mean(err_min ** 2))), 4),
        "median_ae_min": round(float(np.median(abs_err_min)), 4),
        "p90_ae_min": round(float(np.percentile(abs_err_min, 90)), 4),
        "bias_min": round(float(np.mean(err_min)), 4),
        "count": int(len(y_true_sec)),
    }


def _evaluate_outages_and_ranges(
    raw_dir: Path,
    processed_dir: Path,
    artifacts_dir: Path,
) -> dict:
    """Simulate 30s-600s GPS outages on val (fit ranges) & test (evaluate)."""
    trips_df = pd.read_csv(raw_dir / "trips.csv")
    geom_df = pd.read_csv(raw_dir / "route_geometry.csv")
    arrivals_df = pd.read_csv(raw_dir / "stop_arrivals.csv")
    gps_df = pd.read_csv(processed_dir / "gps_validated.csv")
    manifest = json.loads(
        (processed_dir / "split_manifest.json").read_text(encoding="utf-8")
    )
    stats_lookup = json.loads(
        (artifacts_dir / "segment_statistics.json").read_text(encoding="utf-8")
    )

    geom_lookup = _build_route_geom_lookup(geom_df)
    accepted = gps_df[gps_df["clean_validation_status"] == "ACCEPTED"].copy()
    accepted["obs_dt"] = pd.to_datetime(accepted["obs_dt"], utc=True)
    accepted["rcv_dt"] = pd.to_datetime(accepted["rcv_dt"], utc=True)
    gps_by_trip = {
        tid: g.sort_values(["obs_dt", "sequence_number"])
        for tid, g in accepted.groupby("trip_id")
    }
    arr_by_trip = {
        tid: g.sort_values("stop_order")
        for tid, g in arrivals_df.groupby("trip_id")
    }
    trip_meta = trips_df.set_index("trip_id").to_dict(orient="index")

    outage_durations = [30, 60, 120, 300, 600]

    def _collect_outage_rows(trip_ids: list[str]) -> pd.DataFrame:
        rows: list[dict] = []
        for tid in trip_ids:
            meta = trip_meta.get(tid)
            t_gps = gps_by_trip.get(tid)
            t_arr = arr_by_trip.get(tid)
            if meta is None or t_gps is None or t_arr is None or len(t_gps) < 5:
                continue

            rcode = meta["route_code"]
            direction = meta["direction"]
            waypoints, cum_m = geom_lookup[(rcode, direction)]
            stop_wp_indices = list(range(len(waypoints)))
            # Anchor at ~35% into available GPS history
            anchor_idx = max(0, min(len(t_gps) - 2, int(len(t_gps) * 0.35)))
            anchor_row = t_gps.iloc[anchor_idx]
            last_obs_dt = anchor_row["obs_dt"]

            _, bus_prog_m, _ = project_gps_onto_route(
                float(anchor_row["latitude"]),
                float(anchor_row["longitude"]),
                waypoints,
                cum_m,
            )
            tod = time_of_day_bucket(last_obs_dt.tz_convert("Asia/Kolkata").hour)

            for _, srow in t_arr.iterrows():
                sorder = int(srow["stop_order"])
                stop_dist_m = cum_m[sorder - 1]
                arr_dt = pd.to_datetime(srow["actual_arrival"], utc=True)
                if stop_dist_m <= bus_prog_m + 5.0 or arr_dt <= last_obs_dt:
                    continue

                rem_sec, _ = compute_baseline_remaining_time(
                    route_code=rcode,
                    direction=direction,
                    tod_bucket=tod,
                    bus_progress_m=bus_prog_m,
                    target_stop_distance_m=stop_dist_m,
                    cumulative_distances_m=cum_m,
                    stop_waypoint_indices=stop_wp_indices,
                    stats_lookup=stats_lookup,
                )
                anchored_eta = compute_anchored_eta(last_obs_dt, rem_sec)
                residual_sec = (arr_dt - anchored_eta).total_seconds()

                for out_sec in outage_durations:
                    eval_clock = last_obs_dt + pd.Timedelta(seconds=out_sec)
                    if arr_dt > eval_clock:
                        rows.append(
                            {
                                "trip_id": tid,
                                "outage_sec": out_sec,
                                "rem_dist_m": stop_dist_m - bus_prog_m,
                                "residual_sec": residual_sec,
                                "abs_err_min": abs(residual_sec) / 60.0,
                            }
                        )
        return pd.DataFrame(rows)

    val_out_df = _collect_outage_rows(manifest["val_trip_ids"])
    test_out_df = _collect_outage_rows(manifest["test_trip_ids"])

    # Fit empirical 10th-90th residual quantiles on validation outages
    range_table: dict[str, dict[str, float]] = {}
    if not val_out_df.empty:
        for out_sec, grp in val_out_df.groupby("outage_sec"):
            range_table[f"outage_{int(out_sec)}"] = {
                "q10_sec": round(float(np.percentile(grp["residual_sec"], 10)), 2),
                "q90_sec": round(float(np.percentile(grp["residual_sec"], 90)), 2),
                "sample_count": int(len(grp)),
            }
        range_table["GLOBAL"] = {
            "q10_sec": round(float(np.percentile(val_out_df["residual_sec"], 10)), 2),
            "q90_sec": round(float(np.percentile(val_out_df["residual_sec"], 90)), 2),
            "sample_count": int(len(val_out_df)),
        }

    (artifacts_dir / "uncertainty_ranges.json").write_text(
        json.dumps(range_table, indent=2), encoding="utf-8"
    )

    outage_eval: dict[str, dict] = {}
    if not test_out_df.empty:
        for out_sec, grp in test_out_df.groupby("outage_sec"):
            key = f"outage_{int(out_sec)}"
            q_entry = range_table.get(key) or range_table.get("GLOBAL", {"q10_sec": -120.0, "q90_sec": 120.0})
            covered = (grp["residual_sec"] >= q_entry["q10_sec"]) & (
                grp["residual_sec"] <= q_entry["q90_sec"]
            )
            outage_eval[f"{int(out_sec)}s"] = {
                "mae_min": round(float(grp["abs_err_min"].mean()), 4),
                "median_ae_min": round(float(grp["abs_err_min"].median()), 4),
                "range_coverage": round(float(covered.mean()), 4),
                "range_width_min": round(
                    float((q_entry["q90_sec"] - q_entry["q10_sec"]) / 60.0), 2
                ),
                "count": int(len(grp)),
            }

    return {"outage_scenarios": outage_eval, "val_range_table": range_table}


def evaluate_models(
    raw_dir: Path,
    processed_dir: Path,
    artifacts_dir: Path,
    reports_dir: Path,
) -> dict:
    reports_dir.mkdir(parents=True, exist_ok=True)
    feat_df = pd.read_csv(processed_dir / "ml_features.csv")
    eval_meta_df = pd.read_csv(raw_dir / "trip_eval_metadata.csv")
    test_df = feat_df[feat_df["split"] == "test"].merge(
        eval_meta_df[["trip_id", "traffic_scenario"]], on="trip_id", how="left"
    )

    predictor = OfflineEtaPredictor(artifacts_dir)
    y_true = test_df["target_remaining_time_seconds"].to_numpy(dtype=np.float64)
    y_base = test_df["baseline_eta_seconds"].to_numpy(dtype=np.float64)
    y_lgbm = predictor.predict_batch(test_df)

    test_df["lgbm_eta_seconds"] = y_lgbm
    test_df["base_abs_err_min"] = np.abs(y_base - y_true) / 60.0
    test_df["lgbm_abs_err_min"] = np.abs(y_lgbm - y_true) / 60.0

    overall_base = _compute_metrics(y_true, y_base)
    overall_lgbm = _compute_metrics(y_true, y_lgbm)
    pct_imp = (
        round(
            ((overall_base["mae_min"] - overall_lgbm["mae_min"]) / overall_base["mae_min"])
            * 100.0,
            2,
        )
        if overall_base["mae_min"] > 0
        else 0.0
    )

    # Trip-level aggregated MAE
    trip_agg = test_df.groupby("trip_id")[["base_abs_err_min", "lgbm_abs_err_min"]].mean()
    trip_level = {
        "baseline_trip_mae_min": round(float(trip_agg["base_abs_err_min"].mean()), 4),
        "lgbm_trip_mae_min": round(float(trip_agg["lgbm_abs_err_min"].mean()), 4),
    }

    # Slices
    by_direction = {
        d: {
            "baseline": _compute_metrics(
                g["target_remaining_time_seconds"].to_numpy(),
                g["baseline_eta_seconds"].to_numpy(),
            ),
            "lgbm": _compute_metrics(
                g["target_remaining_time_seconds"].to_numpy(),
                g["lgbm_eta_seconds"].to_numpy(),
            ),
        }
        for d, g in test_df.groupby("direction")
    }
    by_route = {
        r: {
            "baseline": _compute_metrics(
                g["target_remaining_time_seconds"].to_numpy(),
                g["baseline_eta_seconds"].to_numpy(),
            ),
            "lgbm": _compute_metrics(
                g["target_remaining_time_seconds"].to_numpy(),
                g["lgbm_eta_seconds"].to_numpy(),
            ),
        }
        for r, g in test_df.groupby("route_code")
    }
    by_traffic = {
        t: {
            "baseline": _compute_metrics(
                g["target_remaining_time_seconds"].to_numpy(),
                g["baseline_eta_seconds"].to_numpy(),
            ),
            "lgbm": _compute_metrics(
                g["target_remaining_time_seconds"].to_numpy(),
                g["lgbm_eta_seconds"].to_numpy(),
            ),
        }
        for t, g in test_df.groupby("traffic_scenario")
    }

    short_mask = test_df["remaining_distance_m"] <= 3000.0
    by_distance = {
        "short_le_3000m": {
            "baseline": _compute_metrics(
                test_df.loc[short_mask, "target_remaining_time_seconds"].to_numpy(),
                test_df.loc[short_mask, "baseline_eta_seconds"].to_numpy(),
            ),
            "lgbm": _compute_metrics(
                test_df.loc[short_mask, "target_remaining_time_seconds"].to_numpy(),
                test_df.loc[short_mask, "lgbm_eta_seconds"].to_numpy(),
            ),
        },
        "long_gt_3000m": {
            "baseline": _compute_metrics(
                test_df.loc[~short_mask, "target_remaining_time_seconds"].to_numpy(),
                test_df.loc[~short_mask, "baseline_eta_seconds"].to_numpy(),
            ),
            "lgbm": _compute_metrics(
                test_df.loc[~short_mask, "target_remaining_time_seconds"].to_numpy(),
                test_df.loc[~short_mask, "lgbm_eta_seconds"].to_numpy(),
            ),
        },
    }

    # Evaluation Charts
    # 1. Baseline vs LightGBM comparison
    fig, ax = plt.subplots(figsize=(7, 4.2))
    metrics_names = ["MAE", "RMSE", "Median AE", "P90 AE"]
    b_vals = [
        overall_base["mae_min"],
        overall_base["rmse_min"],
        overall_base["median_ae_min"],
        overall_base["p90_ae_min"],
    ]
    m_vals = [
        overall_lgbm["mae_min"],
        overall_lgbm["rmse_min"],
        overall_lgbm["median_ae_min"],
        overall_lgbm["p90_ae_min"],
    ]
    x = np.arange(len(metrics_names))
    ax.bar(x - 0.18, b_vals, width=0.35, label="Historical Baseline", color="#64748b")
    ax.bar(x + 0.18, m_vals, width=0.35, label="LightGBM", color="#2563eb")
    ax.set_xticks(x)
    ax.set_xticklabels(metrics_names)
    ax.set_ylabel("Error (minutes)")
    ax.set_title("Held-Out Test Set (75 Trips): Baseline vs. LightGBM")
    ax.legend()
    ax.grid(axis="y", alpha=0.25)
    fig.tight_layout()
    fig.savefig(reports_dir / "eval_baseline_vs_lgbm.png", dpi=140)
    plt.close(fig)

    # 2. Actual vs Predicted scatter (sampled if large)
    sample_df = test_df.sample(n=min(1500, len(test_df)), random_state=42)
    fig, ax = plt.subplots(figsize=(6, 5))
    ax.scatter(
        sample_df["target_remaining_time_seconds"] / 60.0,
        sample_df["lgbm_eta_seconds"] / 60.0,
        alpha=0.35,
        s=12,
        color="#2563eb",
    )
    max_m = max(
        float((sample_df["target_remaining_time_seconds"] / 60.0).max()),
        float((sample_df["lgbm_eta_seconds"] / 60.0).max()),
    )
    ax.plot([0, max_m], [0, max_m], "r--", linewidth=1.2, label="Ideal (y=x)")
    ax.set_title("Actual vs. Predicted Remaining Travel Time (Test Sample)")
    ax.set_xlabel("Actual Remaining Time (minutes)")
    ax.set_ylabel("LightGBM Predicted Time (minutes)")
    ax.legend()
    ax.grid(alpha=0.25)
    fig.tight_layout()
    fig.savefig(reports_dir / "eval_actual_vs_predicted.png", dpi=140)
    plt.close(fig)

    # 3. Prediction error distribution
    fig, ax = plt.subplots(figsize=(7, 4.2))
    ax.hist(
        (y_base - y_true) / 60.0,
        bins=35,
        alpha=0.45,
        label="Baseline Error",
        color="#64748b",
    )
    ax.hist(
        (y_lgbm - y_true) / 60.0,
        bins=35,
        alpha=0.6,
        label="LightGBM Error",
        color="#2563eb",
    )
    ax.axvline(0.0, color="black", linestyle="--", linewidth=1)
    ax.set_title("Prediction Error Distribution (Predicted - Actual)")
    ax.set_xlabel("Error (minutes)")
    ax.set_ylabel("Prediction Rows")
    ax.legend()
    ax.grid(alpha=0.25)
    fig.tight_layout()
    fig.savefig(reports_dir / "eval_error_distribution.png", dpi=140)
    plt.close(fig)

    # 4. Feature Importance
    importances = predictor.booster.feature_importance(importance_type="gain")
    imp_pairs = sorted(
        zip(FEATURE_COLUMNS, importances), key=lambda p: p[1], reverse=True
    )
    fig, ax = plt.subplots(figsize=(8, 5))
    ax.barh(
        [p[0] for p in reversed(imp_pairs)],
        [float(p[1]) for p in reversed(imp_pairs)],
        color="#059669",
    )
    ax.set_title("LightGBM Feature Importance (Gain — Associative, Not Causal)")
    ax.set_xlabel("Total Split Gain")
    fig.tight_layout()
    fig.savefig(reports_dir / "eval_feature_importance.png", dpi=140)
    plt.close(fig)

    # Outage & Uncertainty evaluation
    outage_results = _evaluate_outages_and_ranges(raw_dir, processed_dir, artifacts_dir)

    report = {
        "overall": {
            "baseline": overall_base,
            "lgbm": overall_lgbm,
            "mae_improvement_pct": pct_imp,
        },
        "trip_level": trip_level,
        "by_direction": by_direction,
        "by_route": by_route,
        "by_traffic": by_traffic,
        "by_distance": by_distance,
        "outage_evaluation": outage_results["outage_scenarios"],
        "feature_importance_gain": {k: round(float(v), 2) for k, v in imp_pairs},
    }
    (reports_dir / "evaluation_report.json").write_text(
        json.dumps(report, indent=2), encoding="utf-8"
    )
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate baseline vs LightGBM")
    parser.add_argument("--raw-dir", type=Path, default=DATA_RAW_DIR)
    parser.add_argument("--processed-dir", type=Path, default=DATA_PROCESSED_DIR)
    parser.add_argument("--artifacts-dir", type=Path, default=ARTIFACTS_DIR)
    parser.add_argument("--reports-dir", type=Path, default=REPORTS_ML_DIR)
    args = parser.parse_args()

    report = evaluate_models(
        args.raw_dir, args.processed_dir, args.artifacts_dir, args.reports_dir
    )
    print("Evaluation overall:", json.dumps(report["overall"], indent=2))
    print("Outage evaluation:", json.dumps(report["outage_evaluation"], indent=2))


if __name__ == "__main__":
    main()
