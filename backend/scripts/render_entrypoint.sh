#!/bin/sh
set -eu

if [ "${RUN_DB_INIT_ON_STARTUP:-false}" = "true" ]; then
  echo "[render-init] Running idempotent Alembic migrations..."
  alembic upgrade head
  echo "[render-init] Running idempotent synthetic seed..."
  python -m app.core.seed
  echo "[render-init] Registering LightGBM V2 artifacts..."
  python -m ml_training.training.register_artifacts \
    --artifacts-dir /app/artifacts/models_v2 \
    --reports-dir /app/reports/ml_v2
fi

exec uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-8000}"
