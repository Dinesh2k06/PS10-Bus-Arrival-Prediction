# Stage D2 – GitHub Repository Integrity Audit

**Checkpoint Audited:** `480a723` (plus Stage D1 production config files)  
**Repository Object Store Size (`git count-objects -vH`):** `808` objects, `2.43 MiB`  
**Total Tracked Files (`git ls-files`):** `286` files

---

## 1. Tracked ML Model Artifacts & Checksum Integrity

All five required LightGBM V2 runtime artifacts in `artifacts/models_v2/` are tracked with `.gitattributes` (`-text`) so Windows/Linux line endings never alter SHA-256 checksums:

| File | Size (bytes) | SHA-256 / Role |
| :--- | ---: | :--- |
| `artifacts/models_v2/lgbm_eta_model.txt` | `763,002` | Matches `metadata.json` SHA-256 (`74cf18ab...`); native text booster |
| `artifacts/models_v2/segment_statistics.json` | `28,064` | Matches `metadata.json` SHA-256 (`664f1d72...`); aggregated segment medians |
| `artifacts/models_v2/metadata.json` | `1,325` | `model_version: v2.0.0-e1.1`, `num_features: 14` |
| `artifacts/models_v2/feature_schema.json` | `726` | Matches `metadata.json` SHA-256 (`9b37cb06...`) |
| `artifacts/models_v2/uncertainty_ranges.json` | `596` | Empirical q10/q90 outage uncertainty intervals |

- `lgbm_eta_model.joblib` (`771,699` bytes), `artifacts/models_v1/*.txt`, `artifacts/models/*.txt`, and `artifacts/smoke_models/` remain **excluded** via `.gitignore`.
- Offline training scripts (`ml_training/`), `backend/app/ml/artifact_loader.py`, `backend/app/ml/predictor.py`, and `ml_training/training/register_artifacts.py` are tracked.

---

## 2. Datasets, Fixtures & Largest Tracked Files

- **Excluded Generated Datasets:** `data/raw/*.csv`, `data/raw/*.parquet`, `data/processed/*.csv`, `data/processed/*.parquet`, and `data/v2/` are excluded via `.gitignore`.
- **Tracked Runtime/Test Fixtures:** `data/fixtures/sample_routes_valid.csv` and `data/fixtures/sample_routes_invalid.csv` (small synthetic route CSV fixtures for admin import tests), plus `data/processed/*.json` summary manifests.
- **Top Largest Tracked Files:**
  1. `artifacts/models_v2/lgbm_eta_model.txt` (`763,002` bytes)
  2. `frontend/package-lock.json` (`232,622` bytes)
  3. `reports/ml_v2/eval_actual_vs_predicted.png` (`99,922` bytes)
  4. `reports/ml_v1/eval_actual_vs_predicted.png` (`96,705` bytes)
  5. `reports/ml/eval_actual_vs_predicted.png` (`96,705` bytes)

---

## 3. Secret, `.gitignore` & `.dockerignore` Audit

- **Git History & Tracked Files:** Zero `.env`, `.env.prod`, `.pem`, `.p12`, `.key`, or private credential files exist in `git ls-files` or Git blob history (largest blob in history is `artifacts/models_v2/lgbm_eta_model.txt` at `763 KB` / `frontend/package-lock.json` at `232 KB`).
- **`.gitignore`:** Excludes `.env`, `.env.prod`, `.env.local`, `.env.*.local`, `infrastructure/nginx/certs/`, `infrastructure/nginx/certbot/`, `.venv/`, `frontend/node_modules/`, `frontend/.next/`, generated CSVs, and unused model binaries.
- **`backend/.dockerignore`:** Excludes `.venv`, `venv`, `__pycache__`, `*.py[cod]`, `.pytest_cache`, `.git`, `.env*`.
- **`frontend/.dockerignore`:** Excludes `node_modules`, `.next`, `out`, `.git`, `.env*`, `npm-debug.log*`.
