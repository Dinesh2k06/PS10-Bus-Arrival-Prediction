"""Validate raw historical GPS/trip CSVs and create leakage-safe chronological splits."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

import pandas as pd

ROOT_DIR = Path(__file__).resolve().parents[2]
if str(ROOT_DIR / "backend") not in sys.path:
    sys.path.insert(0, str(ROOT_DIR / "backend"))
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from app.services.geo import haversine_km  # noqa: E402
from ml_training.config import DATA_PROCESSED_DIR, DATA_RAW_DIR, PipelineConfig  # noqa: E402


def validate_datasets(
    raw_dir: Path, processed_dir: Path, cfg: PipelineConfig
) -> dict:
    """Validate raw CSVs, deduplicate, quarantine invalid GPS, and persist clean data."""
    processed_dir.mkdir(parents=True, exist_ok=True)

    trips_df = pd.read_csv(raw_dir / "trips.csv")
    gps_df = pd.read_csv(raw_dir / "gps_history.csv")
    arrivals_df = pd.read_csv(raw_dir / "stop_arrivals.csv")
    routes_df = pd.read_csv(raw_dir / "routes.csv")

    raw_gps_count = len(gps_df)
    valid_trip_ids = set(trips_df["trip_id"])

    # 1. Reference & missing checks
    gps_df = gps_df[gps_df["trip_id"].isin(valid_trip_ids)].copy()
    missing_values_count = int(
        gps_df[
            [
                "trip_id",
                "bus_id",
                "sequence_number",
                "latitude",
                "longitude",
                "speed_kmh",
                "observation_timestamp",
                "receipt_timestamp",
            ]
        ]
        .isna()
        .any(axis=1)
        .sum()
    )
    gps_df = gps_df.dropna(
        subset=[
            "trip_id",
            "bus_id",
            "sequence_number",
            "latitude",
            "longitude",
            "speed_kmh",
            "observation_timestamp",
            "receipt_timestamp",
        ]
    )

    # 2. Parse timestamps
    gps_df["obs_dt"] = pd.to_datetime(gps_df["observation_timestamp"], utc=True)
    gps_df["rcv_dt"] = pd.to_datetime(gps_df["receipt_timestamp"], utc=True)

    # 3. Deduplicate (trip_id, sequence_number), keeping earliest receipt
    gps_df = gps_df.sort_values(["trip_id", "sequence_number", "rcv_dt"])
    dup_mask = gps_df.duplicated(subset=["trip_id", "sequence_number"], keep="first")
    duplicate_count = int(dup_mask.sum())
    gps_df = gps_df[~dup_mask].copy()

    # 4. Bounds & speed validation
    bad_coords_mask = (
        (gps_df["latitude"] < -90.0)
        | (gps_df["latitude"] > 90.0)
        | (gps_df["longitude"] < -180.0)
        | (gps_df["longitude"] > 180.0)
    )
    bad_speed_mask = (gps_df["speed_kmh"] < 0.0) | (
        gps_df["speed_kmh"] > cfg.max_speed_kmh
    )
    invalid_bounds_count = int((bad_coords_mask | bad_speed_mask).sum())

    # 5. Implausible geographic jump check against previous accepted point per trip
    gps_df = gps_df.sort_values(["trip_id", "obs_dt", "sequence_number"]).reset_index(
        drop=True
    )
    statuses: list[str] = []
    reasons: list[str] = []
    jump_count = 0

    prev_by_trip: dict[str, tuple[float, float, pd.Timestamp]] = {}
    for idx, row in gps_df.iterrows():
        if bad_coords_mask.iloc[idx] or bad_speed_mask.iloc[idx]:
            statuses.append("QUARANTINED")
            reasons.append("bounds_or_speed")
            continue

        tid = row["trip_id"]
        lat = float(row["latitude"])
        lon = float(row["longitude"])
        obs_dt = row["obs_dt"]

        if tid in prev_by_trip:
            p_lat, p_lon, p_dt = prev_by_trip[tid]
            dist_km = haversine_km(p_lat, p_lon, lat, lon)
            if dist_km > 0.1:
                elapsed_h = max((obs_dt - p_dt).total_seconds(), 1.0) / 3600.0
                if (dist_km / elapsed_h) > cfg.max_jump_speed_kmh:
                    statuses.append("QUARANTINED")
                    reasons.append("implausible_jump")
                    jump_count += 1
                    continue

        statuses.append("ACCEPTED")
        reasons.append("")
        prev_by_trip[tid] = (lat, lon, obs_dt)

    gps_df["clean_validation_status"] = statuses
    gps_df["rejection_reason"] = reasons
    gps_df["receipt_delay_sec"] = (gps_df["rcv_dt"] - gps_df["obs_dt"]).dt.total_seconds()
    gps_df["is_late_observation"] = gps_df["receipt_delay_sec"] > 10.0

    accepted_df = gps_df[gps_df["clean_validation_status"] == "ACCEPTED"].copy()
    valid_late_count = int(accepted_df["is_late_observation"].sum())

    # Validate stop_arrivals consistency
    missing_arrivals = int(arrivals_df["actual_arrival"].isna().sum())
    assert missing_arrivals == 0, "Found missing actual_arrival labels"
    assert set(trips_df["route_id"]).issubset(set(routes_df["route_id"]))

    gps_df.to_csv(processed_dir / "gps_validated.csv", index=False)

    summary = {
        "raw_gps_count": raw_gps_count,
        "missing_values_count": missing_values_count,
        "duplicate_count": duplicate_count,
        "invalid_bounds_or_speed_count": invalid_bounds_count,
        "implausible_jump_count": jump_count,
        "quarantined_total": invalid_bounds_count + jump_count,
        "accepted_gps_count": len(accepted_df),
        "valid_late_count": valid_late_count,
        "total_trips": len(trips_df),
        "total_stop_arrivals": len(arrivals_df),
    }
    (processed_dir / "validation_summary.json").write_text(
        json.dumps(summary, indent=2), encoding="utf-8"
    )
    return summary


def split_trips_chronologically(
    raw_dir: Path, processed_dir: Path, cfg: PipelineConfig
) -> dict:
    """Split complete trips chronologically (350 train / 75 val / 75 test)."""
    processed_dir.mkdir(parents=True, exist_ok=True)
    trips_df = pd.read_csv(raw_dir / "trips.csv")
    trips_df["actual_dep_dt"] = pd.to_datetime(trips_df["actual_departure"], utc=True)
    trips_df = trips_df.sort_values(
        ["actual_dep_dt", "trip_id"], ascending=[True, True]
    ).reset_index(drop=True)

    n_total = len(trips_df)
    if n_total >= cfg.train_trips + cfg.val_trips + cfg.test_trips:
        n_train = cfg.train_trips
        n_val = cfg.val_trips
    else:
        # Proportional split for small smoke-test runs
        n_train = max(1, int(round(n_total * 0.70)))
        n_val = max(1, int(round(n_total * 0.15)))

    train_ids = trips_df.iloc[:n_train]["trip_id"].tolist()
    val_ids = trips_df.iloc[n_train : n_train + n_val]["trip_id"].tolist()
    test_ids = trips_df.iloc[n_train + n_val :]["trip_id"].tolist()

    assert set(train_ids).isdisjoint(val_ids)
    assert set(train_ids).isdisjoint(test_ids)
    assert set(val_ids).isdisjoint(test_ids)

    manifest = {
        "train_trip_ids": train_ids,
        "val_trip_ids": val_ids,
        "test_trip_ids": test_ids,
        "counts": {
            "train": len(train_ids),
            "val": len(val_ids),
            "test": len(test_ids),
            "total": n_total,
        },
        "boundaries": {
            "train_max_departure": trips_df.iloc[n_train - 1]["actual_departure"],
            "val_min_departure": trips_df.iloc[n_train]["actual_departure"],
            "val_max_departure": trips_df.iloc[n_train + n_val - 1]["actual_departure"],
            "test_min_departure": trips_df.iloc[n_train + n_val]["actual_departure"],
        },
    }
    (processed_dir / "split_manifest.json").write_text(
        json.dumps(manifest, indent=2), encoding="utf-8"
    )
    return manifest


def main() -> None:
    parser = argparse.ArgumentParser(description="Validate & split historical trips")
    parser.add_argument("--raw-dir", type=Path, default=DATA_RAW_DIR)
    parser.add_argument("--processed-dir", type=Path, default=DATA_PROCESSED_DIR)
    args = parser.parse_args()

    cfg = PipelineConfig()
    val_summary = validate_datasets(args.raw_dir, args.processed_dir, cfg)
    split_manifest = split_trips_chronologically(args.raw_dir, args.processed_dir, cfg)
    print("Validation summary:", val_summary)
    print("Split counts:", split_manifest["counts"])


if __name__ == "__main__":
    main()
