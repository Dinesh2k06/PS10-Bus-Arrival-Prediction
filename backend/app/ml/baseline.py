"""Historical segment-speed baseline ETA calculator (shared by evaluation and runtime fallback)."""

from datetime import datetime, timedelta, timezone
from typing import Any

DEFAULT_SPEED_KMH = 28.0
DEFAULT_DWELL_SEC = 60.0
MIN_SPEED_KMH = 3.0


def lookup_segment_stats(
    stats_lookup: dict[str, dict[str, float]],
    *,
    route_code: str,
    direction: str,
    segment_idx: int,
    tod_bucket: str,
    min_samples: int = 5,
) -> tuple[float, float]:
    """Hierarchical lookup returning (speed_kmh, dwell_sec) with safe fallback."""
    candidate_keys = [
        f"{route_code}|{direction}|{segment_idx}|{tod_bucket}",
        f"{route_code}|{direction}|{segment_idx}|ALL",
        f"{route_code}|{direction}|-1|ALL",
        "GLOBAL|ALL|-1|ALL",
    ]
    for key in candidate_keys:
        entry = stats_lookup.get(key)
        if entry and entry.get("sample_count", 0) >= min_samples:
            speed = max(MIN_SPEED_KMH, float(entry.get("median_speed_kmh", DEFAULT_SPEED_KMH)))
            dwell = max(0.0, float(entry.get("median_dwell_sec", DEFAULT_DWELL_SEC)))
            return speed, dwell

    # Fallback if even global has < min_samples (e.g., tiny smoke fixture)
    for key in candidate_keys:
        entry = stats_lookup.get(key)
        if entry and entry.get("sample_count", 0) > 0:
            speed = max(MIN_SPEED_KMH, float(entry.get("median_speed_kmh", DEFAULT_SPEED_KMH)))
            dwell = max(0.0, float(entry.get("median_dwell_sec", DEFAULT_DWELL_SEC)))
            return speed, dwell

    return DEFAULT_SPEED_KMH, DEFAULT_DWELL_SEC


def compute_baseline_remaining_time(
    *,
    route_code: str,
    direction: str,
    tod_bucket: str,
    bus_progress_m: float,
    target_stop_distance_m: float,
    cumulative_distances_m: list[float],
    stop_waypoint_indices: list[int],
    stats_lookup: dict[str, dict[str, float]],
) -> tuple[float, float]:
    """Compute baseline remaining travel time (sec) and current segment historical speed (km/h).

    Remaining travel time = sum of remaining segment travel times
                            + expected intermediate stop dwell times.
    Handles partially completed segments and avoids division by zero.
    """
    if target_stop_distance_m <= bus_progress_m:
        speed, _ = lookup_segment_stats(
            stats_lookup,
            route_code=route_code,
            direction=direction,
            segment_idx=0,
            tod_bucket=tod_bucket,
        )
        return 0.0, speed

    total_travel_sec = 0.0
    current_seg_speed = DEFAULT_SPEED_KMH
    found_current_seg = False

    for seg_idx in range(len(cumulative_distances_m) - 1):
        seg_start = cumulative_distances_m[seg_idx]
        seg_end = cumulative_distances_m[seg_idx + 1]

        if seg_end <= bus_progress_m:
            continue
        if seg_start >= target_stop_distance_m:
            break

        overlap_start = max(seg_start, bus_progress_m)
        overlap_end = min(seg_end, target_stop_distance_m)
        rem_dist_m = max(0.0, overlap_end - overlap_start)

        seg_speed_kmh, seg_dwell_sec = lookup_segment_stats(
            stats_lookup,
            route_code=route_code,
            direction=direction,
            segment_idx=seg_idx,
            tod_bucket=tod_bucket,
        )
        if not found_current_seg:
            current_seg_speed = seg_speed_kmh
            found_current_seg = True

        speed_mps = max(MIN_SPEED_KMH, seg_speed_kmh) / 3.6
        total_travel_sec += rem_dist_m / speed_mps

        # Add expected dwell if seg_idx + 1 is an intermediate stop strictly before target stop
        next_wp_idx = seg_idx + 1
        if (
            next_wp_idx in stop_waypoint_indices
            and cumulative_distances_m[next_wp_idx] < target_stop_distance_m - 1.0
        ):
            total_travel_sec += seg_dwell_sec

    return max(0.0, total_travel_sec), current_seg_speed


def compute_anchored_eta(
    last_observed_at: datetime, remaining_time_seconds: float
) -> datetime:
    """Anchor ETA to the last verified GPS observation timestamp, never wall clock."""
    if last_observed_at.tzinfo is None:
        last_observed_at = last_observed_at.replace(tzinfo=timezone.utc)
    return last_observed_at + timedelta(seconds=max(0.0, remaining_time_seconds))
