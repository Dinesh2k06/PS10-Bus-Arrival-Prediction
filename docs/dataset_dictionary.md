# Dataset Dictionary (PS10 – Day 4)

All raw datasets live in `data/raw/` and processed datasets in `data/processed/` (gitignored due to size; reproducible via `ml_training.run_pipeline`). Zero personal student or parent data is included.

## 1. Raw CSV Schemas (`data/raw/`)
- **`routes.csv` (5 rows):** `route_id`, `route_code`, `route_name`, `route_length_m`
- **`stops.csv` (30 rows):** `stop_id`, `route_id`, `route_code`, `stop_order`, `stop_name`, `latitude`, `longitude`, `stop_type` (`PICKUP` / `SCHOOL`)
- **`route_geometry.csv` (30 rows):** `route_id`, `route_code`, `coordinate_order`, `latitude`, `longitude`, `cumulative_distance_m`
- **`trips.csv` (500 rows, 0.076 MB):** `trip_id`, `bus_id`, `route_id`, `route_code`, `schedule_id`, `direction` (`MORNING` / `EVENING`), `operating_date`, `scheduled_departure`, `actual_departure`, `actual_completion`
- **`gps_history.csv` (147,034 rows, 17.794 MB):** `trip_id`, `bus_id`, `sequence_number`, `latitude`, `longitude`, `speed_kmh`, `observation_timestamp` (UTC), `receipt_timestamp` (UTC), `validation_status`
- **`stop_arrivals.csv` (3,000 rows, 0.354 MB):** `trip_id`, `stop_id`, `stop_order`, `scheduled_arrival`, `actual_arrival`, `actual_departure_from_stop`

## 2. Processed Datasets (`data/processed/`)
- **`gps_validated.csv` (30.01 MB):** Deduplicated (`2,769` duplicates removed), validated (`141,649` `ACCEPTED`, `2,616` `QUARANTINED`, `7,170` valid late observations).
- **`split_manifest.json`:** Chronological split (`350` train, `75` val, `75` test trips; zero overlapping IDs).
- **`ml_features.csv` (394,362 rows, 66.126 MB):** `275,035` train, `59,329` val, `59,998` test rows with 14 `FEATURE_COLUMNS`, `baseline_eta_seconds`, and `target_remaining_time_seconds`.
