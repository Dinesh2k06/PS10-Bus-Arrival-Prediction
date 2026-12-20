# Proposed Schedule Calibration Plan (Diagnostic Only)

## Observed Constraint
Following E1.1's introduction of the synthetic Central Bus Depot origin, morning depot-to-Stop-1 distances range from **5.48 km to 14.87 km**, whereas the inherited morning schedules allocate a **10-minute** window between departure and Pickup Stop 1.

## E3 Diagnostic Behaviour
- `GET /api/v1/admin/schedules/detail` computes `estimated_minutes_at_35kmh = (depot_to_stop1_km / 35.0) * 60` and flags `feasible = false` with a warning banner in the Admin Schedules tab when the 10-minute window is exceeded.
- Existing schedules, historical datasets, and LightGBM V2 (`v2.0.0-e1.1`) remain **unmodified** in E3.

## Proposed Future Calibration Strategy
1. Update morning schedule departure times (or shift Stop 1–5 planned arrivals) so each route's depot-to-Stop-1 window reflects `ceil(depot_to_stop1_km / 30 km/h * 60)` plus a 2-minute buffer.
2. Regenerate the 500-trip synthetic V3 dataset and retrain LightGBM V3 so `schedule_deviation_sec` aligns with the calibrated schedule before activating in production.
