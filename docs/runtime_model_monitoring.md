# Runtime Model Monitoring (`GET /api/v1/admin/ai/runtime-monitoring`)

## Methodology
Runtime monitoring compares persisted `eta_predictions` rows against verified `trip_stops.actual_arrival_at` timestamps for the same `(trip_id, target_stop_id)`:
1. Only predictions made **before** `actual_arrival_at` with a horizon of at least `60` seconds (`(actual_arrival_at - prediction_timestamp) >= 60s`) are eligible, preventing trivial zero-horizon distortion.
2. At most **one** prediction (the latest eligible prediction) is selected per `(trip_id, target_stop_id)` pair.
3. A minimum threshold of `5` evaluated pairs (`minimum_sample_threshold = 5`) is enforced before reporting `runtime_mae_minutes` and `runtime_bias_minutes`. When fewer than `5` pairs exist, `sufficient_data` is `false` and the UI displays an explicit insufficient-sample notice rather than fabricated or noisy statistics.

## Tracked Operational Signals
- Total persisted `eta_predictions`
- Completed `trip_stops` count
- Evaluated stop-prediction pairs count
- Prediction method distribution (`LIGHTGBM`, `HISTORICAL_FALLBACK`, etc.)
- GPS freshness distribution at prediction time
