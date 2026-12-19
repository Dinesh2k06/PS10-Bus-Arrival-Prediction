# Model Evaluation Report (PS10 – Day 4)

## 1. Held-Out Test Set Results (75 Trips · 59,998 Prediction Rows)

| Model | MAE (min) | RMSE (min) | Median AE (min) | P90 AE (min) | Bias (min) |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **Historical Baseline** | `10.1341` | `17.0453` | `4.1789` | `28.9875` | `-8.8352` |
| **LightGBM (`v1.0.0-day4`)** | `5.5977` | `9.4970` | `2.3491` | `15.7272` | `-0.3090` |

- **MAE Improvement:** **`44.76%`** reduction over the historical segment-speed baseline.
- **Trip-Level Aggregated MAE:** Baseline `6.4671 min` vs. LightGBM `4.2609 min`.

## 2. Sliced Test Performance (MAE in minutes)
- **Direction:** Morning (`11.7266` → `5.5780`), Evening (`8.4266` → `5.6188`)
- **Distance:** Short `<= 3000m` (`3.8017` → `1.5632`), Long `> 3000m` (`13.9267` → `8.0140`)
- **Traffic Scenario (eval only):** Heavy (`22.1225` → `8.5205`), Moderate (`5.1826` → `4.0810`), Normal (`3.6665` → `4.3423`)
- **Routes:** `RT-01` (`9.2743` → `6.3108`), `RT-02` (`15.8148` → `7.3941`), `RT-03` (`3.5215` → `2.9499`), `RT-04` (`5.1797` → `3.2106`), `RT-05` (`11.6405` → `6.0322`)

## 3. Feature Importance & Limitations
Top gain features: `remaining_distance_m`, `current_speed_kmh`, `hist_remaining_segment_time_sec`, `recent_avg_speed_kmh`, `remaining_stops`, `schedule_deviation_sec`. Gain reflects split contribution on synthetic data and does **not** imply real-world causality.

## 4. Generated Charts (`reports/ml/`)
- `eda_trip_durations_by_traffic.png`, `eda_speed_and_dwell_distributions.png`, `eda_data_quality_summary.png`
- `eval_baseline_vs_lgbm.png`, `eval_actual_vs_predicted.png`, `eval_error_distribution.png`, `eval_feature_importance.png`
