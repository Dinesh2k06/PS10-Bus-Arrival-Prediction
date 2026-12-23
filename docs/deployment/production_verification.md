# Stage D2 – Production Configuration & Resource Verification

## 1. Production Configuration Audit

- **Same-Origin Routing & Auth:** `docker-compose.prod.yml` builds `frontend` with `NEXT_PUBLIC_API_URL` set to the public HTTPS origin (`https://<domain>`) and passes `.env.prod` (`ENVIRONMENT=production`, `COOKIE_SECURE=true`, `COOKIE_SAMESITE=lax`, `CORS_ORIGINS=https://<domain>`). Double-submit CSRF (`ps10_csrf_token` + `X-CSRF-Token`) and HttpOnly JWT cookies operate over HTTPS on the same origin.
- **SSE Streaming (`infrastructure/nginx/ps10.conf`):** `/api/v1/parent/trips/*/stream` configures `proxy_http_version 1.1`, `Connection ""`, `proxy_buffering off`, `proxy_cache off`, `chunked_transfer_encoding on`, `X-Accel-Buffering no`, and `proxy_read_timeout 3600s`.
- **Internal Networking:** Only `nginx` publishes ports (`80:80`, `443:443`). `postgres`, `redis`, `backend`, `frontend`, `celery-worker`, and `celery-beat` communicate strictly on `ps10_internal`.
- **Restart Policies & Health Checks:** All 7 services use `restart: unless-stopped`; `postgres`, `redis`, `backend`, `frontend`, and `celery-worker` define active health checks.
- **Persistence & Seeding:** Named volumes `postgres_prod_data` and `redis_prod_data` persist database and Redis AOF state. Migrations (`alembic upgrade head`) and synthetic seeding (`python -m app.core.seed`) run cleanly against an empty database, while LightGBM V2 loads directly from `/app/artifacts/models_v2` without retraining.

---

## 2. Measured Container Resource Usage (5 Active Simulated Buses)

Measured via `docker stats --no-stream` on the local 6-service Docker stack with **5 buses actively simulated** (`DEMONSTRATION` mode, 10s GPS updates):

| Container | CPU % | Memory Usage |
| :--- | ---: | ---: |
| `ps10-frontend` | `0.00%` | `144.8 MiB` |
| `ps10-backend` | `0.25%` | `166.9 MiB` |
| `ps10-celery-beat` | `0.00%` | `162.0 MiB` |
| `ps10-celery-worker` | `0.14%` | `268.2 MiB` |
| `ps10-postgres` | `0.03%` | `48.71 MiB` |
| `ps10-redis` | `2.16%` | `9.992 MiB` |
| **Measured 6-Service Total** | **`2.58%`** | **`800.6 MiB`** |

- **Estimated Production Total (with Nginx + Ubuntu ARM64 OS):** `~800.6 MiB` + `~30 MiB` (Nginx) + `~400 MiB` (Ubuntu ARM64 OS) ≈ **`~1.23 GiB` steady-state RAM** (comfortably within Oracle Cloud Always Free `24 GiB` ARM64).
- **Build Dependencies Note:** `backend/requirements.txt` includes `pytest==8.3.5`, `httpx==0.28.1`, and `pip-audit==2.9.0` for container-side testing/auditing; these are small and do not affect runtime memory.

---

## 3. Verification Scope: Executed vs. Deferred to Cloud Server

### Actually Executed Locally
- `git ls-files`, SHA-256 checksum check, `.gitignore` / `.dockerignore` verification, and fresh-clone LightGBM V2 inference verification (Stage D1/D2).
- `docker compose -f docker-compose.prod.yml --env-file .env.prod.example config -q` (`exit code 0`).
- Live 5-bus simulation + `docker stats` measurement, admin/parent login + CSRF verification, and `/api/v1/health/ready` (`ml_model: v2.0.0-e1.1`).
- **Disk Space Assessment:** Local C: drive has `~27.87 GiB` free (`29,930,266,624` bytes); Docker uses `3.302 GB` images + `1.827 GB` build cache. A duplicate full production stack build locally (`~1.5–2.0 GiB` additional images/volumes) was intentionally skipped to avoid unnecessary SSD duplication.

### Deferred to Cloud Server
- Building images natively on `linux/arm64` (`docker compose -f docker-compose.prod.yml --env-file .env.prod up --build -d`).
- Live DNS resolution, Let's Encrypt certificate bootstrap (`certbot`), and HTTPS/SSE verification through `nginx`.
