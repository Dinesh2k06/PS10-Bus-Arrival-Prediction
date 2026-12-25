# Stage D3.1 / Final Cloud Deployment Plan (Render Free + Vercel + Neon + Upstash)

**Target Free-Tier Stack (₹0, No Credit Card):**
- **Frontend:** Vercel Hobby (Next.js 15 App Router with same-origin `/api/*` rewrite proxy)
- **Backend:** Render Free Web Service (Docker, `512 MB` RAM, `0.1` CPU, ephemeral disk, ~15m idle spin-down)
- **PostgreSQL:** Neon Free Tier (AWS Oregon, TLS `sslmode=require`)
- **Redis:** Upstash Free Tier (Oregon, `500,000` commands/month, `250 MB` storage, TLS `rediss://`)

---

## 1. Architecture & Integrated Background Tasks

```mermaid
flowchart LR
    Browser["Parent / Admin Browser"] -->|HTTPS Same-Origin| Vercel["Vercel Next.js + /api/* Rewrite"]
    Vercel -->|Proxied REST & SSE| Render["Render Free Docker (FastAPI + LightGBM V2 + SimRunner + Embedded Worker)"]
    Render -->|TLS postgresql+psycopg2| Neon[("Neon PostgreSQL")]
    Render -->|TLS rediss://| Upstash[("Upstash Redis")]
```

- **`backend/Dockerfile.render` (Repo Root `.` Build Context):** Installs `libgomp1` + `backend/requirements.txt`, bakes all 5 pretrained LightGBM V2 artifacts (`artifacts/models_v2/*`), `reports/ml_v2/evaluation_report.json`, `ml_training/training/register_artifacts.py`, and `backend/scripts/render_entrypoint.sh` into `/app/`, and binds `uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}`.
- **Embedded Worker (`backend/app/workers/embedded.py`):** Enabled only when `ENABLE_EMBEDDED_WORKER=true`. Runs `monitor_gps_freshness_task()` and `process_outbox_task()` every `EMBEDDED_WORKER_INTERVAL_SECONDS` (`10s` default) and `cleanup_inactive_trip_caches_task()` every `300s` inside FastAPI's `lifespan` without needing paid Celery Worker/Beat services.
- **Local & VM Preservation:** `ENABLE_EMBEDDED_WORKER` defaults to `false`, preserving `docker-compose.yml` and `docker-compose.prod.yml` unchanged.

---

## 2. Complete Render Environment Variables (`KEY=VALUE`)

```env
ENVIRONMENT=production
LOG_LEVEL=INFO
API_V1_PREFIX=/api/v1
DATABASE_URL=postgresql://ps10_runtime_user:replace_with_runtime_password@ep-example-pooler.us-west-2.aws.neon.tech/neondb?sslmode=require
REDIS_URL=rediss://default:replace_with_upstash_token@example.upstash.io:6379
CORS_ORIGINS=https://your-app.vercel.app
JWT_SECRET_KEY=replace_with_64_char_cryptographically_random_hex_secret
JWT_ALGORITHM=HS256
JWT_ISSUER=ps10-bus-portal
JWT_AUDIENCE=ps10-bus-portal-users
ACCESS_TOKEN_EXPIRE_MINUTES=15
REFRESH_TOKEN_EXPIRE_DAYS=7
COOKIE_SECURE=true
COOKIE_SAMESITE=lax
LOGIN_RATE_LIMIT_MAX_ATTEMPTS=5
LOGIN_RATE_LIMIT_WINDOW_SECONDS=60
ENABLE_EMBEDDED_WORKER=true
EMBEDDED_WORKER_INTERVAL_SECONDS=10
RUN_DB_INIT_ON_STARTUP=false
ML_ARTIFACTS_DIR=/app/artifacts/models_v2
SEED_ADMIN_PASSWORD=replace_with_strong_demo_admin_password
SEED_PARENT_PASSWORD=replace_with_strong_demo_parent_password
```

### Vercel Environment Variables
```env
NEXT_PUBLIC_API_URL=
BACKEND_PROXY_URL=https://your-render-service.onrender.com
```

---

## 3. Neon Database Initialization, Restricted Role & RLS

Neon's project owner role (`neondb_owner`) owns tables and bypasses RLS by default. To preserve strict Row-Level Security (`NOBYPASSRLS`):

1. **Connect with Neon Direct (non-pooler) Owner URL** from a local machine (or temporarily set `RUN_DB_INIT_ON_STARTUP=true` on first Render boot if running without local Python):
   ```bash
   cd backend
   # Set DATABASE_URL to Neon DIRECT owner URL (not -pooler)
   alembic upgrade head
   python -m app.core.seed
   python -m ml_training.training.register_artifacts --artifacts-dir ../artifacts/models_v2 --reports-dir ../reports/ml_v2
   ```
   - `alembic upgrade head` creates `ps10_app_runtime` (`NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS`) and enables RLS policies on `students`, `parent_student_links`, `student_assignments`, `trips`, `deletion_requests`, `gps_records`, and `notifications`.
   - `app.core.seed` and `register_artifacts` are both **idempotent** (safe to re-run).

2. **Create Restricted Runtime Login Role in Neon SQL Editor** (so runtime queries never bypass RLS):
   ```sql
   CREATE ROLE ps10_runtime_user WITH LOGIN PASSWORD 'replace_with_strong_runtime_password'
     NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;
   GRANT ps10_app_runtime TO ps10_runtime_user;
   GRANT USAGE ON SCHEMA public TO ps10_runtime_user;
   GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO ps10_runtime_user;
   ```
   Use `ps10_runtime_user` in Render's `DATABASE_URL`!

3. **Initialization Without Paid Render Shell / Pre-Deploy Commands:**
   - **Recommended:** Run `alembic upgrade head`, `seed`, and `register_artifacts` once from your local terminal against Neon's direct URL before deploying Render (keep `RUN_DB_INIT_ON_STARTUP=false` for fast cold starts).
   - **Alternative (Zero Local Python):** Set `RUN_DB_INIT_ON_STARTUP=true` with the owner `DATABASE_URL` for the initial deploy, verify `/api/v1/health/ready`, then switch Render `DATABASE_URL` to `ps10_runtime_user` and set `RUN_DB_INIT_ON_STARTUP=false`.

---

## 4. Upstash Redis (`rediss://`) Compatibility & Command Budget

- **Verified Code Usage:**
  - `backend/app/core/redis_client.py`: `redis.Redis.from_url(settings.redis_connection_url, ...)` natively supports `rediss://` TLS.
  - `gps_cache.py`: Uses Lua `client.eval(...)` for atomic GPS sequence/timestamp updates and `client.publish(...)` / `pubsub` for SSE fan-out—both supported on Upstash Redis.
  - `tasks.py`: Uses standard `SET key "1" NX EX 4` distributed locks.
- **Monthly Command Budget (`500,000` commands/month free limit):**
  - Idle awake polling (10s interval): `~4` cmds/tick = `~1,440` cmds/hour.
  - Active 5-bus demo + SSE: `~15–25` cmds/tick = `~5,400–9,000` cmds/hour.
  - **Safe Demo Limit:** Up to **40–50 hours/month** of active awake sessions (`~200k–400k` commands/month). Do **not** configure external 24/7 keep-alive pingers, as 24/7 awake polling (`~1.04M` cmds/month) would exceed Upstash's `500,000`/month quota. Always cancel/complete demo trips when finished.

---

## 5. Vercel Same-Origin Proxy, Auth, CSRF & SSE

- `frontend/next.config.ts` rewrites `/api/:path*` to `${BACKEND_PROXY_URL}/api/:path*` when `BACKEND_PROXY_URL` is configured, while `NEXT_PUBLIC_API_URL=""` uses relative `/api/v1/...` URLs in `api-client.ts`.
- **Auth & CSRF:** Requests stay same-origin on `https://your-app.vercel.app`, so `HttpOnly` JWT cookies (`COOKIE_SECURE=true`, `COOKIE_SAMESITE=lax`) and double-submit `X-CSRF-Token` work without third-party cookie blocking.
- **SSE Reconnection:** Vercel serverless/edge rewrites close long-lived streams after ~60s–300s; the parent dashboard's `EventSource` reconnects automatically and fetches a fresh snapshot.

---

## 6. Step-by-Step Deployment Instructions

1. **Neon:** Create database -> run `alembic upgrade head`, `python -m app.core.seed`, and `register_artifacts` locally against Neon Direct URL -> create `ps10_runtime_user` (`NOBYPASSRLS`) via SQL Editor.
2. **Upstash:** Copy the `rediss://` TLS URL from Upstash Oregon dashboard.
3. **Render:** Create **Web Service** -> Environment: **Docker** -> Dockerfile Path: `backend/Dockerfile.render` -> Docker Build Context Directory: `.` -> Plan: **Free** -> paste the `KEY=VALUE` env vars above -> Deploy -> verify `GET https://<render-url>/api/v1/health/ready` returns `ml_model: up (v2.0.0-e1.1)`.
4. **Vercel:** Import repo -> Root Directory: `frontend` -> set `NEXT_PUBLIC_API_URL=` (empty) and `BACKEND_PROXY_URL=https://<render-url>` -> Deploy.
5. **Update Render `CORS_ORIGINS`:** Set `CORS_ORIGINS=https://<your-vercel-domain>` on Render and trigger a quick restart/deploy.

---

## 7. Remaining Limitations & Blockers

- **Local Render Image Build Not Executed:** `Dockerfile.render` and `render_entrypoint.sh` were inspected and tested at the Python/config/entrypoint level inside `ps10-backend`, but a separate full `docker build -f backend/Dockerfile.render` was not run locally to avoid duplicating ~1.5 GB of Docker layers on limited local SSD.
- **Idle Spin-Down (~15m):** Render Free sleeps after 15 minutes of inactivity (~30–50s cold start) and clears in-memory simulator state (durable DB trips/GPS persist in Neon).
- **512 MB RAM / 0.1 CPU:** Suitable for single-worker functional demos (1–5 buses); 20-bus load testing is unsuitable on Render Free.
