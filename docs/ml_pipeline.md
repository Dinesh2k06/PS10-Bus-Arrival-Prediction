# Offline ML Training Pipeline (PS10 – Day 4)

## 1. Separation of Training & Runtime Inference
- **Offline Training (`ml_training/`):** Generates 500 synthetic historical trips, validates GPS records, runs EDA, builds leakage-safe features, trains `LGBMRegressor`, and saves versioned artifacts to `artifacts/models/`.
- **Shared Runtime Contract (`backend/app/ml/`):** `feature_contract.py`, `baseline.py`, `artifact_loader.py`, and `predictor.py` guarantee identical feature ordering, route projection, and fallback logic between training and Day 5 FastAPI inference.

## 2. Reproducible Commands
Run the entire 7-stage pipeline with one command:
```powershell
.\backend\.venv\Scripts\python.exe -m ml_training.run_pipeline
```
Rapid 5-day smoke test:
```powershell
.\backend\.venv\Scripts\python.exe -m ml_training.run_pipeline --smoke --seed 99
```
Individual stage modules:
1. `python -m ml_training.simulation.generate_historical`
2. `python -m ml_training.preprocessing.validate_and_split`
3. `python -m ml_training.evaluation.eda`
4. `python -m ml_training.feature_engineering.build_features`
5. `python -m ml_training.training.train_lgbm`
6. `python -m ml_training.evaluation.evaluate_models`

## 3. Synthetic Assumptions & Limitations
- 500 trips across 5 buses, 50 weekdays, and morning/evening shifts (`50%` Normal 25–45 km/h, `30%` Moderate 15–30 km/h, `20%` Heavy 5–15 km/h, 30–120s stop dwells, 0–10 min departure delays).
- Includes simulated Gaussian GPS noise, 4% missing points, 25% trip outages (40–240s), 5% late receipts, 2% duplicates, and 1.5% invalid test points.
- These are synthetic Coimbatore corridor assumptions, not real-world traffic telemetry; production-level accuracy is not claimed.
