"""Reproducible Exploratory Data Analysis (EDA) for historical synthetic trips."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd

ROOT_DIR = Path(__file__).resolve().parents[2]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from ml_training.config import DATA_PROCESSED_DIR, DATA_RAW_DIR, REPORTS_ML_DIR  # noqa: E402


def run_eda(raw_dir: Path, processed_dir: Path, reports_dir: Path) -> dict:
    reports_dir.mkdir(parents=True, exist_ok=True)

    trips_df = pd.read_csv(raw_dir / "trips.csv")
    eval_meta_df = pd.read_csv(raw_dir / "trip_eval_metadata.csv")
    arrivals_df = pd.read_csv(raw_dir / "stop_arrivals.csv")
    gps_df = pd.read_csv(processed_dir / "gps_validated.csv")
    val_summary = json.loads(
        (processed_dir / "validation_summary.json").read_text(encoding="utf-8")
    )

    trips_df = trips_df.merge(eval_meta_df, on="trip_id", how="left")
    trips_df["dep_dt"] = pd.to_datetime(trips_df["actual_departure"], utc=True)
    trips_df["comp_dt"] = pd.to_datetime(trips_df["actual_completion"], utc=True)
    trips_df["duration_min"] = (
        trips_df["comp_dt"] - trips_df["dep_dt"]
    ).dt.total_seconds() / 60.0

    arrivals_df["arr_dt"] = pd.to_datetime(arrivals_df["actual_arrival"], utc=True)
    arrivals_df["dep_dt"] = pd.to_datetime(
        arrivals_df["actual_departure_from_stop"], utc=True
    )
    arrivals_df["dwell_sec"] = (
        arrivals_df["dep_dt"] - arrivals_df["arr_dt"]
    ).dt.total_seconds()
    inter_dwell = arrivals_df[arrivals_df["dwell_sec"] > 0.5]["dwell_sec"]

    accepted_gps = gps_df[gps_df["clean_validation_status"] == "ACCEPTED"]
    obs_per_trip = accepted_gps.groupby("trip_id").size()

    # Chart 1: Trip duration by traffic scenario
    fig, ax = plt.subplots(figsize=(8, 4.5))
    for scenario in ["NORMAL", "MODERATE", "HEAVY"]:
        sub = trips_df[trips_df["traffic_scenario"] == scenario]["duration_min"]
        if len(sub) > 0:
            ax.hist(sub, bins=18, alpha=0.55, label=f"{scenario} (n={len(sub)})")
    ax.set_title("Historical Trip Duration Distribution by Traffic Scenario")
    ax.set_xlabel("Trip Duration (minutes)")
    ax.set_ylabel("Number of Trips")
    ax.legend()
    ax.grid(alpha=0.25)
    fig.tight_layout()
    fig.savefig(reports_dir / "eda_trip_durations_by_traffic.png", dpi=140)
    plt.close(fig)

    # Chart 2: Speed & Stop Dwell Distributions
    fig, axes = plt.subplots(1, 2, figsize=(10, 4))
    axes[0].hist(accepted_gps["speed_kmh"], bins=25, color="#2563eb", alpha=0.8)
    axes[0].set_title("Accepted GPS Speed Distribution")
    axes[0].set_xlabel("Speed (km/h)")
    axes[0].set_ylabel("Observations")
    axes[0].grid(alpha=0.25)

    axes[1].hist(inter_dwell, bins=20, color="#059669", alpha=0.8)
    axes[1].set_title("Intermediate Stop Dwell Distribution")
    axes[1].set_xlabel("Dwell Duration (seconds)")
    axes[1].set_ylabel("Stop Events")
    axes[1].grid(alpha=0.25)
    fig.tight_layout()
    fig.savefig(reports_dir / "eda_speed_and_dwell_distributions.png", dpi=140)
    plt.close(fig)

    # Chart 3: Departure delay & GPS quality summary
    fig, axes = plt.subplots(1, 2, figsize=(10, 4))
    axes[0].hist(trips_df["departure_delay_sec"] / 60.0, bins=20, color="#d97706", alpha=0.85)
    axes[0].set_title("Departure Delay Distribution")
    axes[0].set_xlabel("Departure Delay (minutes)")
    axes[0].set_ylabel("Trips")
    axes[0].grid(alpha=0.25)

    labels = ["Accepted", "Duplicates", "Quarantined", "Valid Late"]
    counts = [
        val_summary["accepted_gps_count"],
        val_summary["duplicate_count"],
        val_summary["quarantined_total"],
        val_summary["valid_late_count"],
    ]
    axes[1].bar(labels, counts, color=["#10b981", "#6366f1", "#ef4444", "#f59e0b"])
    axes[1].set_title("GPS Telemetry Quality Breakdown")
    axes[1].set_ylabel("Record Count")
    axes[1].grid(axis="y", alpha=0.25)
    fig.tight_layout()
    fig.savefig(reports_dir / "eda_data_quality_summary.png", dpi=140)
    plt.close(fig)

    eda_summary = {
        "trips_total": int(len(trips_df)),
        "trips_per_bus": trips_df.groupby("bus_id").size().to_dict(),
        "trips_per_direction": trips_df.groupby("direction").size().to_dict(),
        "traffic_distribution": trips_df.groupby("traffic_scenario").size().to_dict(),
        "duration_min": {
            "mean": round(float(trips_df["duration_min"].mean()), 2),
            "median": round(float(trips_df["duration_min"].median()), 2),
            "min": round(float(trips_df["duration_min"].min()), 2),
            "max": round(float(trips_df["duration_min"].max()), 2),
        },
        "gps_obs_per_trip": {
            "mean": round(float(obs_per_trip.mean()), 2),
            "min": int(obs_per_trip.min()),
            "max": int(obs_per_trip.max()),
        },
        "speed_kmh_mean": round(float(accepted_gps["speed_kmh"].mean()), 2),
        "dwell_sec_mean": round(float(inter_dwell.mean()), 2) if len(inter_dwell) else 0.0,
        "departure_delay_min_mean": round(
            float((trips_df["departure_delay_sec"] / 60.0).mean()), 2
        ),
        "validation_summary": val_summary,
    }
    (reports_dir / "eda_summary.json").write_text(
        json.dumps(eda_summary, indent=2), encoding="utf-8"
    )
    return eda_summary


def main() -> None:
    parser = argparse.ArgumentParser(description="Run EDA on historical datasets")
    parser.add_argument("--raw-dir", type=Path, default=DATA_RAW_DIR)
    parser.add_argument("--processed-dir", type=Path, default=DATA_PROCESSED_DIR)
    parser.add_argument("--reports-dir", type=Path, default=REPORTS_ML_DIR)
    args = parser.parse_args()

    summary = run_eda(args.raw_dir, args.processed_dir, args.reports_dir)
    print("EDA summary:", json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
