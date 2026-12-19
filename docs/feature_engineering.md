# Feature Engineering & Leakage Prevention (PS10 – Day 4)

## 1. Approved Feature Contract (`backend/app/ml/feature_contract.py`)
14 ordered features shared identically between training and runtime inference:
1. `remaining_distance_m` (`float32`): Distance from projected observed GPS coordinate to target stop.
2. `current_speed_kmh` (`float32`): Latest accepted observed speed.
3. `recent_avg_speed_kmh` (`float32`): Mean of up to last 5 observations received by prediction time.
4. `hist_segment_speed_kmh` (`float32`): Historical segment speed with hierarchical fallback.
5. `hist_remaining_segment_time_sec` (`float32`): Historical baseline remaining travel time.
6. `current_segment_idx` (`int32`): 0-based projected route segment index.
7. `target_stop_order` (`int32`): 1-based target stop order.
8. `remaining_stops` (`int32`): Number of stops remaining.
9. `elapsed_trip_seconds` (`float32`): Seconds since observable trip start.
10. `hour_of_day` (`int32`): Local `Asia/Kolkata` hour (`0–23`).
11. `day_of_week` (`int32`): Weekday (`0–4`).
12. `schedule_deviation_sec` (`float32`): Observable elapsed time minus expected scheduled elapsed time at projected progress.
13. `route_code_idx` (`int32`): Categorical encoding (`RT-01`..`RT-05` → `0..4`).
14. `direction_idx` (`int32`): Categorical encoding (`MORNING` → `0`, `EVENING` → `1`).

## 2. Leakage Prevention Guarantees
- **Chronological Split:** Complete trips sorted by `(actual_departure, trip_id)` into `350` train / `75` val / `75` test.
- **Historical Stats Isolation:** Validation and test features use segment statistics fitted strictly on `train` trips; training rows use an expanding window (`actual_completion < trip.actual_departure`).
- **Receipt-Time Causality:** Late GPS observations (`receipt_timestamp > prediction_time + 10s`) are excluded from fresh-GPS training rows.
- **No Hidden State:** Progress is computed via `project_gps_onto_route()` from noisy observed GPS coordinates, never from hidden simulator progress or traffic labels.
