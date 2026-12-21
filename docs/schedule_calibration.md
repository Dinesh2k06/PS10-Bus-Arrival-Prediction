# Route-Specific Schedule Calibration (`E3.1`)

## Calibration Formula
For each segment `i` of a schedule:
- `segment_travel_seconds = max(min_segment_seconds, round(segment_distance_m / (expected_speed_kmh / 3.6)))`
- `min_segment_seconds = 120` (2 minutes)
- `buffer_seconds = 30` per segment (configurable, added once per segment, never double-counted with dwell)
- `dwell_seconds`: historical `median_dwell_sec` clamped to `[30, 120]` seconds (fallback `60`s) at intermediate passenger stops, and `0`s at the final destination.

## Reference Speeds
- Selected from V2 training-only `segment_statistics.json` keyed by `ROUTE|DIRECTION|SEGMENT_IDX|TIME_OF_DAY_BUCKET`.
- Documented normal-operating fallbacks when statistics are unavailable: `24.0 km/h` (morning) and `22.0 km/h` (evening).

## Morning vs Evening Scheduling
- **Morning (`MORNING`)**: Anchored backwards from the existing target school arrival time (`07:50:00`), preserving `Depot -> 5 Pickup Stops -> School` and allowing route-specific departure times.
- **Evening (`EVENING`)**: Anchored forwards from the existing school departure time (`15:30:00`), preserving `School -> 5 Drop-off Stops` without adding a depot return leg.

## Approval & Safety
- Schedules remain in **preview mode** until an authorised administrator explicitly confirms (`confirm_apply = true`).
- Applying calibration updates only `schedules` and `schedule_stops` for future trips; active trips, completed trips, `trip_stops` snapshots, and existing notifications are untouched.
- Previous schedule snapshots are saved in `schedule_calibration_audits` and logged in `access_logs`.
