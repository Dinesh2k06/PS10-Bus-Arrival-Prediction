# Stage E3.1 Verification Report

## Automated Checks
- **Frontend TypeScript (`npx tsc --noEmit`)**: Passed (0 errors).
- **Frontend ESLint (`npm run lint`)**: Passed (0 warnings or errors).
- **Frontend Production Build (`docker compose build frontend`)**: Passed.
- **Alembic Migration (`f1a2b3c4d5e6`)**: Applied to both `ps10_bus_portal` and `ps10_bus_portal_test`.
- **Backend Tests (`pytest -v` in `ps10-backend`)**: **42/42 passed** (38 existing + 4 new E3.1 tests in `backend/tests/test_e3_1_schedule_calibration.py`).
- **ML Pipeline Tests (`ml_training/tests/test_ml_pipeline.py`)**: **5/5 passed**.
- **Total Automated Tests**: **47/47 passed**.

## Docker Compose Services (`docker compose ps`)
- `ps10-postgres`, `ps10-redis`, `ps10-backend`, `ps10-frontend`, `ps10-celery-worker`: healthy.
- `ps10-celery-beat`: running (`Up`).

## Schedule Activation Status
Calibrated schedules are **available in preview mode** in the Admin Control Centre (`Routes & Schedules` tab) and remain unapplied in the seeded database until an administrator explicitly reviews and confirms activation.
