"""Shared feature contract and route-projection utilities (prevents training-serving skew)."""

import math
from typing import Any

ROUTE_CODE_TO_IDX: dict[str, int] = {
    "RT-01": 0,
    "RT-02": 1,
    "RT-03": 2,
    "RT-04": 3,
    "RT-05": 4,
}

DIRECTION_TO_IDX: dict[str, int] = {
    "MORNING": 0,
    "EVENING": 1,
}

FEATURE_COLUMNS: list[str] = [
    "remaining_distance_m",
    "current_speed_kmh",
    "recent_avg_speed_kmh",
    "hist_segment_speed_kmh",
    "hist_remaining_segment_time_sec",
    "current_segment_idx",
    "target_stop_order",
    "remaining_stops",
    "elapsed_trip_seconds",
    "hour_of_day",
    "day_of_week",
    "schedule_deviation_sec",
    "route_code_idx",
    "direction_idx",
]

CATEGORICAL_FEATURES: list[str] = ["route_code_idx", "direction_idx"]


def time_of_day_bucket(hour: int) -> str:
    """Map local hour (0-23) to a coarse time-of-day category."""
    if hour < 10:
        return "MORNING_PEAK"
    if hour < 15:
        return "MIDDAY"
    return "EVENING_PEAK"


def project_gps_onto_route(
    lat: float,
    lon: float,
    waypoints: list[tuple[float, float]],
    cumulative_distances_m: list[float],
) -> tuple[int, float, float]:
    """Project an observed (lat, lon) onto the nearest route geometry segment.

    Returns:
        (segment_idx, progress_along_route_m, perpendicular_error_m)
    """
    if len(waypoints) < 2:
        return 0, 0.0, 0.0

    # Local equirectangular scaling around Coimbatore (~11 deg N)
    cos_lat = math.cos(math.radians(lat))
    m_per_deg_lat = 111_320.0
    m_per_deg_lon = 111_320.0 * cos_lat

    px = lon * m_per_deg_lon
    py = lat * m_per_deg_lat

    best_seg = 0
    best_progress_m = 0.0
    best_dist_sq = float("inf")

    for i in range(len(waypoints) - 1):
        lat1, lon1 = waypoints[i]
        lat2, lon2 = waypoints[i + 1]
        ax, ay = lon1 * m_per_deg_lon, lat1 * m_per_deg_lat
        bx, by = lon2 * m_per_deg_lon, lat2 * m_per_deg_lat

        dx = bx - ax
        dy = by - ay
        seg_len_sq = dx * dx + dy * dy
        if seg_len_sq <= 1e-9:
            t = 0.0
        else:
            t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / seg_len_sq))

        proj_x = ax + t * dx
        proj_y = ay + t * dy
        dist_sq = (px - proj_x) ** 2 + (py - proj_y) ** 2

        if dist_sq < best_dist_sq:
            best_dist_sq = dist_sq
            best_seg = i
            seg_start_m = cumulative_distances_m[i]
            seg_end_m = cumulative_distances_m[i + 1]
            best_progress_m = seg_start_m + t * (seg_end_m - seg_start_m)

    return best_seg, best_progress_m, math.sqrt(best_dist_sq)


def validate_feature_dict(row: dict[str, Any]) -> None:
    """Ensure all required features are present and numeric/finite."""
    for col in FEATURE_COLUMNS:
        if col not in row:
            raise ValueError(f"Missing required feature: {col}")
        val = float(row[col])
        if math.isnan(val) or math.isinf(val):
            raise ValueError(f"Feature {col} is NaN or Inf")
