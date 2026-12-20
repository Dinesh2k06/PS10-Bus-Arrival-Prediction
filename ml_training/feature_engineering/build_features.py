"""Leakage-safe historical segment statistics & ML feature engineering."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

import numpy as np
import pandas as pd

ROOT_DIR = Path(__file__).resolve().parents[2]
if str(ROOT_DIR / "backend") not in sys.path:
    sys.path.insert(0, str(ROOT_DIR / "backend"))
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from app.ml.baseline import compute_baseline_remaining_time  # noqa: E402
from app.ml.feature_contract import (  # noqa: E402
    DIRECTION_TO_IDX,
    FEATURE_COLUMNS,
    ROUTE_CODE_TO_IDX,
    project_gps_onto_route,
    time_of_day_bucket,
)
from ml_training.config import DATA_PROCESSED_DIR, DATA_RAW_DIR  # noqa: E402


def _build_route_geom_lookup(
    geom_df: pd.DataFrame,
) -> dict[tuple[str, str], tuple[list[tuple[float, float]], list[float]]]:
    """Return (waypoints, cumulative_distances_m) per (route_code, direction)."""
    lookup: dict[tuple[str, str], tuple[list[tuple[float, float]], list[float]]] = {}
    for rcode, grp in geom_df.groupby("route_code"):
        grp_sorted = grp.sort_values("coordinate_order")
        pts = list(zip(grp_sorted["latitude"].astype(float), grp_sorted["longitude"].astype(float)))
        cum_m = grp_sorted["cumulative_distance_m"].astype(float).tolist()
        total_m = cum_m[-1]
        lookup[(str(rcode), "MORNING")] = (pts, cum_m)

        base_pts = pts[1:] if len(pts) >= 7 else pts
        base_cum = cum_m[1:] if len(cum_m) >= 7 else cum_m
        rev_pts = list(reversed(base_pts))
        rev_cum = [total_m - d for d in reversed(base_cum)]
        lookup[(str(rcode), "EVENING")] = (rev_pts, rev_cum)
    return lookup


def _compute_trip_segment_observations(
    trips_sub: pd.DataFrame,
    arrivals_df: pd.DataFrame,
    geom_lookup: dict[tuple[str, str], tuple[list[tuple[float, float]], list[float]]],
) -> pd.DataFrame:
    """Extract segment travel times, speeds, and stop dwells from completed trips."""
    arr_by_trip = {
        tid: grp.sort_values("stop_order")
        for tid, grp in arrivals_df.groupby("trip_id")
    }
    rows: list[dict] = []
    for _, trip in trips_sub.iterrows():
        tid = trip["trip_id"]
        rcode = trip["route_code"]
        direction = trip["direction"]
        arr_grp = arr_by_trip.get(tid)
        if arr_grp is None or len(arr_grp) < 2:
            continue

        _, cum_m = geom_lookup[(rcode, direction)]
        dep_dt = pd.to_datetime(trip["actual_departure"], utc=True)
        local_hour = dep_dt.tz_convert("Asia/Kolkata").hour
        tod = time_of_day_bucket(local_hour)

        arr_times = pd.to_datetime(arr_grp["actual_arrival"], utc=True).tolist()
        dep_times = pd.to_datetime(
            arr_grp["actual_departure_from_stop"], utc=True
        ).tolist()

        for seg_idx in range(len(arr_times) - 1):
            seg_dist_m = max(1.0, cum_m[seg_idx + 1] - cum_m[seg_idx])
            seg_start_t = dep_times[seg_idx]
            seg_end_t = arr_times[seg_idx + 1]
            travel_sec = max(1.0, (seg_end_t - seg_start_t).total_seconds())
            speed_kmh = (seg_dist_m / travel_sec) * 3.6

            # Dwell at next stop (if intermediate stop)
            dwell_sec = 0.0
            if seg_idx + 1 < len(arr_times) - 1:
                dwell_sec = max(
                    0.0, (dep_times[seg_idx + 1] - arr_times[seg_idx + 1]).total_seconds()
                )

            rows.append(
                {
                    "trip_id": tid,
                    "actual_completion": trip["actual_completion"],
                    "route_code": rcode,
                    "direction": direction,
                    "segment_idx": seg_idx,
                    "tod_bucket": tod,
                    "travel_sec": travel_sec,
                    "speed_kmh": speed_kmh,
                    "dwell_sec": dwell_sec,
                }
            )
    return pd.DataFrame(rows)


def aggregate_segment_stats(seg_obs_df: pd.DataFrame) -> dict[str, dict[str, float]]:
    """Build hierarchical lookup dictionary from segment observations."""
    stats: dict[str, dict[str, float]] = {}
    if seg_obs_df.empty:
        return stats

    def _summarize(df_grp: pd.DataFrame) -> dict[str, float]:
        return {
            "median_speed_kmh": round(float(df_grp["speed_kmh"].median()), 3),
            "mean_speed_kmh": round(float(df_grp["speed_kmh"].mean()), 3),
            "median_travel_time_sec": round(float(df_grp["travel_sec"].median()), 3),
            "std_travel_time_sec": round(
                float(df_grp["travel_sec"].std(ddof=0)), 3
            ),
            "median_dwell_sec": round(float(df_grp["dwell_sec"].median()), 3),
            "sample_count": int(len(df_grp)),
        }

    for (rc, dr, si, tod), g in seg_obs_df.groupby(
        ["route_code", "direction", "segment_idx", "tod_bucket"]
    ):
        stats[f"{rc}|{dr}|{si}|{tod}"] = _summarize(g)

    for (rc, dr, si), g in seg_obs_df.groupby(["route_code", "direction", "segment_idx"]):
        stats[f"{rc}|{dr}|{si}|ALL"] = _summarize(g)

    for (rc, dr), g in seg_obs_df.groupby(["route_code", "direction"]):
        stats[f"{rc}|{dr}|-1|ALL"] = _summarize(g)

    stats["GLOBAL|ALL|-1|ALL"] = _summarize(seg_obs_df)
    return stats


def build_features(raw_dir: Path, processed_dir: Path) -> dict[str, int]:
    """Generate leakage-safe ML features and baseline predictions for train/val/test."""
    trips_df = pd.read_csv(raw_dir / "trips.csv")
    geom_df = pd.read_csv(raw_dir / "route_geometry.csv")
    arrivals_df = pd.read_csv(raw_dir / "stop_arrivals.csv")
    gps_df = pd.read_csv(processed_dir / "gps_validated.csv")
    manifest = json.loads(
        (processed_dir / "split_manifest.json").read_text(encoding="utf-8")
    )

    train_set = set(manifest["train_trip_ids"])
    val_set = set(manifest["val_trip_ids"])
    test_set = set(manifest["test_trip_ids"])

    def _assign_split(tid: str) -> str:
        if tid in train_set:
            return "train"
        if tid in val_set:
            return "val"
        return "test"

    trips_df["split"] = trips_df["trip_id"].map(_assign_split)
    trips_df["dep_dt"] = pd.to_datetime(trips_df["actual_departure"], utc=True)
    trips_df["comp_dt"] = pd.to_datetime(trips_df["actual_completion"], utc=True)
    trips_df["sched_dep_dt"] = pd.to_datetime(trips_df["scheduled_departure"], utc=True)

    geom_lookup = _build_route_geom_lookup(geom_df)

    # Fit train-only segment statistics (for val, test, and runtime artifact)
    train_trips_df = trips_df[trips_df["split"] == "train"].copy()
    train_seg_obs = _compute_trip_segment_observations(
        train_trips_df, arrivals_df, geom_lookup
    )
    train_stats_lookup = aggregate_segment_stats(train_seg_obs)
    (processed_dir / "segment_statistics.json").write_text(
        json.dumps(train_stats_lookup, indent=2), encoding="utf-8"
    )

    # For expanding-window leak-free training features, pre-index train segment obs by completion time
    if not train_seg_obs.empty:
        train_seg_obs["comp_dt"] = pd.to_datetime(
            train_seg_obs["actual_completion"], utc=True
        )

    # Only use ACCEPTED GPS observations; for each prediction time t_obs,
    # exclude late observations whose receipt_timestamp > t_obs (not yet received)
    accepted_gps = gps_df[gps_df["clean_validation_status"] == "ACCEPTED"].copy()
    accepted_gps["obs_dt"] = pd.to_datetime(accepted_gps["obs_dt"], utc=True)
    accepted_gps["rcv_dt"] = pd.to_datetime(accepted_gps["rcv_dt"], utc=True)

    gps_by_trip = {
        tid: grp.sort_values(["obs_dt", "sequence_number"])
        for tid, grp in accepted_gps.groupby("trip_id")
    }
    arr_by_trip = {
        tid: grp.sort_values("stop_order")
        for tid, grp in arrivals_df.groupby("trip_id")
    }

    feature_rows: list[dict] = []
    # Cache expanding stats per operating_date for speed & strict causality
    expanding_cache: dict[str, dict[str, dict[str, float]]] = {}

    for _, trip in trips_df.iterrows():
        tid = trip["trip_id"]
        split = trip["split"]
        rcode = trip["route_code"]
        direction = trip["direction"]
        dep_dt = trip["dep_dt"]
        sched_dep_dt = trip["sched_dep_dt"]

        t_gps = gps_by_trip.get(tid)
        t_arr = arr_by_trip.get(tid)
        if t_gps is None or t_arr is None or t_gps.empty:
            continue

        waypoints, cum_m = geom_lookup[(rcode, direction)]
        total_route_m = max(1.0, cum_m[-1])
        stop_wp_indices = list(range(len(waypoints)))

        # Choose leakage-safe stats lookup:
        # - For val/test: strictly train-only stats
        # - For train: strictly prior completed trips (actual_completion < dep_dt)
        if split in ("val", "test"):
            stats_lookup = train_stats_lookup
        else:
            op_date_key = str(trip["operating_date"])
            if op_date_key not in expanding_cache:
                prior_obs = train_seg_obs[train_seg_obs["comp_dt"] < dep_dt]
                expanding_cache[op_date_key] = aggregate_segment_stats(prior_obs)
            stats_lookup = expanding_cache[op_date_key]

        arr_records = [
            {
                "stop_id": r["stop_id"],
                "stop_order": int(r["stop_order"]),
                "wp_idx": wp_k,
                "stop_dist_m": cum_m[wp_k],
                "actual_arr_dt": pd.to_datetime(r["actual_arrival"], utc=True),
            }
            for wp_k, (_, r) in enumerate(t_arr.iterrows())
        ]
        # Scheduled total trip duration (5 intervals * 7 min = 2100s)
        sched_total_sec = 2100.0

        # Observable GPS points: fresh (not delayed beyond 10s at prediction time)
        obs_times = t_gps["obs_dt"].tolist()
        rcv_times = t_gps["rcv_dt"].tolist()
        lats = t_gps["latitude"].astype(float).tolist()
        lons = t_gps["longitude"].astype(float).tolist()
        speeds = t_gps["speed_kmh"].astype(float).tolist()

        for i in range(len(obs_times)):
            t_obs = obs_times[i]
            # At prediction time t_obs, only use observations already received (rcv_dt <= t_obs + 10s)
            if (rcv_times[i] - t_obs).total_seconds() > 10.0:
                continue

            recent_speeds = [
                speeds[j]
                for j in range(max(0, i - 4), i + 1)
                if rcv_times[j] <= rcv_times[i]
            ]
            recent_avg_speed = (
                float(np.mean(recent_speeds)) if recent_speeds else speeds[i]
            )

            seg_idx, bus_progress_m, _ = project_gps_onto_route(
                lats[i], lons[i], waypoints, cum_m
            )

            local_dt = t_obs.tz_convert("Asia/Kolkata")
            tod = time_of_day_bucket(local_dt.hour)
            elapsed_sec = max(0.0, (t_obs - dep_dt).total_seconds())
            expected_elapsed_at_pos = (bus_progress_m / total_route_m) * sched_total_sec
            obs_from_sched = (t_obs - sched_dep_dt).total_seconds()
            sched_dev_sec = obs_from_sched - expected_elapsed_at_pos

            for stop_rec in arr_records:
                if stop_rec["wp_idx"] == 0:
                    continue
                if stop_rec["stop_dist_m"] <= bus_progress_m + 5.0:
                    continue
                rem_sec = (stop_rec["actual_arr_dt"] - t_obs).total_seconds()
                if rem_sec < 0.0:
                    continue

                rem_dist_m = max(0.0, stop_rec["stop_dist_m"] - bus_progress_m)
                baseline_sec, hist_seg_speed = compute_baseline_remaining_time(
                    route_code=rcode,
                    direction=direction,
                    tod_bucket=tod,
                    bus_progress_m=bus_progress_m,
                    target_stop_distance_m=stop_rec["stop_dist_m"],
                    cumulative_distances_m=cum_m,
                    stop_waypoint_indices=stop_wp_indices,
                    stats_lookup=stats_lookup,
                )

                rem_stops = max(1, stop_rec["stop_order"] - (seg_idx + 1))

                feature_rows.append(
                    {
                        "trip_id": tid,
                        "split": split,
                        "route_code": rcode,
                        "direction": direction,
                        "target_stop_id": stop_rec["stop_id"],
                        "observation_timestamp": t_obs.isoformat(),
                        "remaining_distance_m": np.float32(rem_dist_m),
                        "current_speed_kmh": np.float32(speeds[i]),
                        "recent_avg_speed_kmh": np.float32(recent_avg_speed),
                        "hist_segment_speed_kmh": np.float32(hist_seg_speed),
                        "hist_remaining_segment_time_sec": np.float32(baseline_sec),
                        "current_segment_idx": np.int32(seg_idx),
                        "target_stop_order": np.int32(stop_rec["stop_order"]),
                        "remaining_stops": np.int32(rem_stops),
                        "elapsed_trip_seconds": np.float32(elapsed_sec),
                        "hour_of_day": np.int32(local_dt.hour),
                        "day_of_week": np.int32(local_dt.weekday()),
                        "schedule_deviation_sec": np.float32(sched_dev_sec),
                        "route_code_idx": np.int32(ROUTE_CODE_TO_IDX[rcode]),
                        "direction_idx": np.int32(DIRECTION_TO_IDX[direction]),
                        "baseline_eta_seconds": float(baseline_sec),
                        "target_remaining_time_seconds": float(rem_sec),
                    }
                )

    feat_df = pd.DataFrame(feature_rows)
    feat_df.to_csv(processed_dir / "ml_features.csv", index=False)
    return {
        "total_rows": len(feat_df),
        "train_rows": int((feat_df["split"] == "train").sum()),
        "val_rows": int((feat_df["split"] == "val").sum()),
        "test_rows": int((feat_df["split"] == "test").sum()),
        "feature_count": len(FEATURE_COLUMNS),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Build leakage-safe ML features")
    parser.add_argument("--raw-dir", type=Path, default=DATA_RAW_DIR)
    parser.add_argument("--processed-dir", type=Path, default=DATA_PROCESSED_DIR)
    args = parser.parse_args()

    counts = build_features(args.raw_dir, args.processed_dir)
    print("Feature engineering complete:", counts)


if __name__ == "__main__":
    main()
