# Stage D1 – Cloud Deployment Readiness Audit (RouteNexa / PS10 – Education)

**Checkpoint:** `480a723` (synchronized with `origin/main`)  
**Target Platform:** Ubuntu 24.04 LTS ARM64 (`VM.Standard.A1.Flex`, Oracle Cloud Always Free Tier, ₹0/month)  
**Scope:** Audit and production packaging for the 6-service stack + Nginx reverse proxy without modifying local development behaviour or deploying publicly.

---

## 1. Dockerfiles & Docker Compose ARM64 Audit

| Service | Image / Base | `linux/arm64` Support | Notes |
| :--- | :--- | :--- | :--- |
| `postgres` | `postgres:16-alpine` | Native multi-arch | Private on `ps10_internal`; persistent `postgres_prod_data` volume |
| `redis` | `redis:7-alpine` | Native multi-arch | Private on `ps10_internal`; AOF + `maxmemory 128mb` + `redis_prod_data` |
| `backend` | `python:3.10-slim` + `libgomp1` | Native multi-arch | `libgomp1` available on Debian Trixie ARM64; no host port published in prod |
| `celery-worker` | `python:3.10-slim` + `libgomp1` | Native multi-arch | Shares backend image; concurrency `2` |
| `celery-beat` | `python:3.10-slim` + `libgomp1` | Native multi-arch | Uses `--schedule=/tmp/celerybeat-schedule` |
| `frontend` | `node:22-alpine` | Native multi-arch | Next.js 15 SWC resolves `@next/swc-linux-arm64-musl` automatically |
| `nginx` | `nginx:1.27-alpine` | Native multi-arch | Added in `docker-compose.prod.yml` as sole public entry (`80`, `443`) |

---

## 2. Dependency & Pretrained LightGBM V2 Compatibility

- **Python (`backend/requirements.txt`):** `fastapi==0.115.12`, `uvicorn[standard]==0.34.2`, `pydantic==2.11.4`, `sqlalchemy==2.0.40`, `psycopg2-binary==2.9.10`, `alembic==1.15.2`, `redis==5.2.1`, `celery==5.4.0`, `argon2-cffi==23.1.0`, `numpy==1.26.4`, `pandas==2.2.3`, `scikit-learn==1.6.1`, `lightgbm==4.6.0`, `joblib==1.4.2` — all publish official `aarch64` (`manylinux_2_17_aarch64` / `manylinux2014_aarch64`) wheels on PyPI.
- **Pretrained LightGBM V2 Model (`v2.0.0-e1.1`):**
  - Tracked in Git (`artifacts/models_v2/lgbm_eta_model.txt`, `metadata.json`, `feature_schema.json`, `segment_statistics.json`, `uncertainty_ranges.json` with `.gitattributes` `-text` preserving SHA-256 checksums).
  - Plain-text LightGBM booster (`lgbm_eta_model.txt`) is architecture-independent between x86_64 and ARM64—**no retraining required**.
  - Mounted read-only at `/app/artifacts/models_v2` in `backend`, `celery-worker`, and `celery-beat`.

---

## 3. Hardcoded URLs, Dev Configs & Windows Path Audit

| Location | Finding | Production Resolution |
| :--- | :--- | :--- |
| `frontend/Dockerfile` | `ARG NEXT_PUBLIC_API_URL=http://localhost:8000` default | Overridden in `docker-compose.prod.yml` via `build.args.NEXT_PUBLIC_API_URL` (`https://ps10.example.com`) |
| `frontend/src/lib/api-client.ts` | Fallback `"http://127.0.0.1:8000"` when `NEXT_PUBLIC_API_URL` is unset | Build-time `NEXT_PUBLIC_API_URL` set to HTTPS origin; `127.0.0.1`/`localhost` rewrite only activates when `window.location.hostname` is local |
| `frontend/src/app/page.tsx` | Initial `useState("http://127.0.0.1:8000")` before `useEffect` | Updates to `getApiBaseUrl()` on client mount |
| `backend/app/core/config.py` | Defaults `COOKIE_SECURE=False`, `CORS_ORIGINS=["http://localhost:3000", ...]` | Overridden via `.env.prod` (`ENVIRONMENT=production`, `COOKIE_SECURE=true`, `COOKIE_SAMESITE=lax`, `CORS_ORIGINS=https://...`) |
| `docker-compose.yml` | Publishes `127.0.0.1:3000` and `127.0.0.1:8000` directly | Preserved for local dev; `docker-compose.prod.yml` publishes **only** Nginx `80:80` and `443:443` |
| Windows paths | None inside app/container code (`.gitattributes` and `README.md` docs only) | Container paths use POSIX `/app/...` and `/tmp/celerybeat-schedule` |

---

## 4. Production Packaging Created

1. **`docker-compose.prod.yml`:** 7-service stack (`postgres`, `redis`, `backend`, `frontend`, `celery-worker`, `celery-beat`, `nginx`) with `json-file` log rotation (`10m` x `3`), persistent `postgres_prod_data` and `redis_prod_data`, private `ps10_internal` network, and read-only `./artifacts` mount.
2. **`infrastructure/nginx/ps10.conf`:** HTTP-to-HTTPS redirect, ACME challenge root, TLS 1.2/1.3, HSTS/frame/content-type security headers, `/api/v1/parent/trips/*/stream` SSE proxy (`proxy_buffering off`, `proxy_cache off`, `X-Accel-Buffering no`, `proxy_read_timeout 3600s`), `/api/` backend proxy, and `/` frontend proxy.
3. **`.env.prod.example`:** Production environment template (`COOKIE_SECURE=true`, `COOKIE_SAMESITE=lax`, strong secret placeholders). `.gitignore` updated to exclude `.env.prod`, `infrastructure/nginx/certs/`, and `infrastructure/nginx/certbot/`.

---

## 5. Deployment, Persistence, Backup, Restart & Rollback Runbook

### Initial Deployment on Ubuntu ARM64 VM
```bash
git clone <repo-url> && cd PS10-BusArrival
cp .env.prod.example .env.prod   # set domain, CORS_ORIGINS, NEXT_PUBLIC_API_URL, strong secrets
# Update server_name & cert paths in infrastructure/nginx/ps10.conf and obtain Let's Encrypt certs
docker compose -f docker-compose.prod.yml --env-file .env.prod up --build -d
docker exec ps10-prod-backend alembic upgrade head
docker exec ps10-prod-backend python -m app.core.seed
curl -fsS https://<your-domain>/api/v1/health/ready
```
*(Optional)* To populate `model_versions` / `segment_statistics` tables in PostgreSQL: run `ml_training.training.register_artifacts` pointing at `artifacts/models_v2`. Runtime LightGBM inference already loads directly from `/app/artifacts/models_v2` without this step.

### Backup (PostgreSQL + Env)
```bash
docker exec ps10-prod-postgres pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc > "backup_$(date +%F_%H%M).dump"
```

### Restart & Rollback
- **Restart:** `docker compose -f docker-compose.prod.yml --env-file .env.prod restart`
- **Rollback:** `git checkout <previous-commit>` -> `docker compose -f docker-compose.prod.yml --env-file .env.prod up --build -d` (and restore `.dump` with `pg_restore` if schema changed).

---

## 6. Resource Sizing Estimate (Oracle Cloud Always Free ARM64 – ₹0)

| Resource | Measured / Estimated Usage | Recommended VM Allocation (Always Free Max: 4 OCPU / 24 GiB RAM / 200 GiB) |
| :--- | :--- | :--- |
| **RAM** | ~772 MiB (6 services) + ~30 MiB (Nginx) ≈ **~802 MiB** steady state (~1.6–2.0 GiB peak during `next build` / `pip install`) | **2–4 OCPUs, 6–12 GiB RAM** (fits comfortably within Always Free 4 OCPU / 24 GiB) |
| **Storage** | ~4–6 GiB Docker images + ~1 GiB DB/logs | **50 GiB** boot volume (within 200 GiB free quota) |
| **Bandwidth** | ~5–20 GB/month for synthetic demo & 10s SSE updates | Well under **10 TB/month** Always Free egress |

---

## 7. Compatibility Notes & Unresolved Deployment Blockers

- **ARM64 Build Not Executed Locally:** Local host is Windows x86_64; actual `linux/arm64` Docker image build (`docker compose -f docker-compose.prod.yml build`) has not yet been executed on an ARM64 runner/VM.
- **Domain, DNS & TLS Certificates:** `ps10.example.com` is a placeholder in `ps10.conf` and `.env.prod.example`; a real domain/DuckDNS hostname, open Oracle Security List + `ufw` ports `80`/`443`, and Let's Encrypt certificate issuance are required before live HTTPS startup.
- **Synthetic Demo Credentials:** Ensure `SEED_ADMIN_PASSWORD` and `SEED_PARENT_PASSWORD` in `.env.prod` are rotated from dev defaults before any public exposure.
