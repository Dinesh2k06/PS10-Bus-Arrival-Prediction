# GPS Recovery Reconciliation (`E3.2`)

## Root Cause Fixed
Previously:
1. `gps_ingest.py` gated `evaluate_verified_arrival_and_completion` on `is_live_fresh=(freshness == GpsFreshness.LIVE)`, so buffered historical observations replayed after a GPS outage were ignored for arrival verification.
2. `eta_service.py` checked only `ts.actual_arrival_at is not None`, so any stop passed without confirmation continued receiving LightGBM/baseline predictions (with `remaining_distance_m` clamped to `0.0`), causing a resuming/increasing countdown for an already-passed stop.

## Reconciliation Pipeline (`stop_reconciliation.py`)
1. On every `ACCEPTED` GPS observation (including buffered or out-of-order historical observations), `reconcile_trip_stops_from_gps_history` scans all `ACCEPTED` `GpsRecord`s chronologically by `(recorded_at ASC, sequence_number ASC)`.
2. Quarantined/rejected GPS observations are never used for reconciliation.
3. **Verified Historical Arrival (`ARRIVED_CONFIRMED`)**: Two consecutive chronological `ACCEPTED` observations within `50m` of the stop, `speed_kmh <= 5.0 km/h`, and within `350m` of the stop's route progress set `actual_arrival_at` to the **historical observation timestamp** (never reconnect time) and emit a deduplicated `ARRIVAL` event.
4. **Passed Without Confirmation (`PASSED_UNCONFIRMED`)**: Sustained directional route progress beyond `target_stop_dist_m + 150m` (or `> 400m` after a long outage) marks unresolved stops `PASSED_UNCONFIRMED` without fabricating `actual_arrival_at`, and emits a deduplicated `STOP_PASSED_UNCONFIRMED` event.
5. **No Cache Regression**: Out-of-order historical observations never overwrite the newer verified GPS location in Redis.
6. **Final Destination**: Trip auto-completes (`COMPLETED`) only when the final destination stop reaches `ARRIVED_CONFIRMED`.
