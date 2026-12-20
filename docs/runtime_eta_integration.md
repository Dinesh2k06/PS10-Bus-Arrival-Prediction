# Runtime ETA Integration (Day 5)

## Model Loading & Validation
- `RuntimeMlService` (`backend/app/ml/runtime_service.py`) loads `artifacts/models/lgbm_eta_model.txt`, `feature_schema.json`, `segment_statistics.json`, and `metadata.json` from the read-only Docker mount `/app/artifacts/models`.
- SHA-256 checksums, feature ordering (`FEATURE_COLUMNS`), and categorical encodings (`ROUTE_CODE_TO_IDX`, `DIRECTION_TO_IDX`) are validated on startup in `backend/app/main.py` before marking `ModelVersion.is_active = True`.
- If artifact loading fails, `/api/v1/health/ready` reports `ml_model.status = "fallback"` while keeping GPS tracking and historical baseline fallback operational.

## Runtime Feature Engineering & Parity
- `build_runtime_feature_row()` reuses `project_gps_onto_route()`, `time_of_day_bucket()`, and `compute_baseline_remaining_time()` from `backend/app/ml/feature_contract.py` and `baseline.py` to prevent training-serving skew.
- Only accepted GPS observations received at or before the trigger observation are used; late historical GPS observations (`obs_ts < cached_obs_ts`) cannot overwrite newer cached ETA state.

## Freshness & Fallback Rules
- `LIVE` (`<= 30s`): LightGBM batch inference (`LIGHTGBM`), `predicted_arrival = obs_ts + remaining_seconds`.
- `STALE` (`30–120s`): Historical segment-speed fallback (`HISTORICAL_FALLBACK`), anchored to `obs_ts`.
- `EXTENDED_OUTAGE` (`120–600s`): Low-confidence historical estimate (`LOW_CONFIDENCE_FALLBACK`), anchored to `obs_ts`.
- `UNAVAILABLE` (`> 600s` or no GPS): `predicted_arrival = null`, `delay_flag = null`; scheduled pickup time is displayed.
