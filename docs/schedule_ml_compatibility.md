# ML Compatibility Audit & V2 Validation Under Calibrated Schedules

## Feature Impact Analysis (`v2.0.0-e1.1`)
- **`hour_of_day`**: Morning calibrated departures (`06:20`–`07:02` IST) remain strictly inside `MORNING_PEAK` (`hour < 10`), so `segment_statistics.json` keys and `time_of_day_bucket` remain 100% compatible.
- **`schedule_deviation_sec`**: In `REAL_TIME` mode, calibrated schedules align `scheduled_departure` with realistic route durations, reducing artificial early-trip deviation; in `DEMONSTRATION` mode, `trip_service.py` shifts the trip snapshot relative to the demonstration start time.
- **Spatial & Speed Features** (`remaining_distance_m`, `current_speed_kmh`, `recent_avg_speed_kmh`, `hist_segment_speed_kmh`, `hist_remaining_segment_time_sec`, `current_segment_idx`, `target_stop_order`, `remaining_stops`, `elapsed_trip_seconds`, `route_code_idx`, `direction_idx`): Unchanged.

## Held-Out V2 Test Validation (`validate_calibrated_schedules.py`, `n = 95,203`)
Evaluated without modifying V1/V2 artifacts (`reports/ml_v2/calibration_validation_report.json`):
- **Historical Baseline**: MAE `15.8406` min, RMSE `25.9707` min, Median AE `6.8387` min, P90 AE `47.1986` min, Bias `-13.6212` min.
- **V2 Original**: MAE `8.1930` min, RMSE `13.9914` min, Median AE `3.7589` min, P90 AE `22.4976` min, Bias `+0.5065` min.
- **V2 Under Calibrated Clock & Deviation Shift**: MAE `8.1330` min, RMSE `13.9077` min, Median AE `3.6785` min, P90 AE `22.3448` min, Bias `+0.1502` min.
  - Near-stop (`<= 3 km`): MAE `1.7436` min, Median AE `0.7301` min.
  - Morning: MAE `8.9649` min; Evening: MAE `6.2548` min.

## Retraining Decision
**Retain V2 (`v2.0.0-e1.1`).** No degradation occurred under calibrated schedule feature shifts (`8.1330` vs `8.1930` min MAE), and V2 outperforms the baseline by 48.66%. V3 retraining is not required.
