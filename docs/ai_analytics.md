# Offline AI Model Analytics (`GET /api/v1/admin/ai/offline-analytics`)

## Source Artifacts
The endpoint reads verified evaluation reports and model metadata mounted read-only inside Docker (`/app/artifacts` and `/app/reports`):
- Active V2 Model: `artifacts/models_v2/metadata.json` (`v2.0.0-e1.1`)
- Active V2 Evaluation: `reports/ml_v2/evaluation_report.json`
- Preserved V1 Evaluation: `reports/ml_v1/evaluation_report.json`

## Preserved Synthetic Evaluation Metrics
- **V2 (`v2.0.0-e1.1`, depot-corrected morning + preserved evening routes)**:
  - Evaluated on held-out synthetic test trips (`75` test trips from `500` total trips).
  - Baseline and LightGBM MAE, improvement percentage, and directional/traffic slices are displayed directly from `reports/ml_v2/evaluation_report.json`.
- **V1 (`v1.0.0-day4`, archived pre-depot configuration)**:
  - Baseline MAE: `10.1341` minutes
  - LightGBM MAE: `5.5977` minutes (`44.76%` improvement)

All offline metrics are clearly labelled as synthetic held-out test evaluations and are never mixed with live runtime observations.
