# Stage D3.1 – Render Free-Tier Deployment Plan (₹0, No Credit Card)

**Target Stack:**
- **Frontend:** Vercel (Hobby / Free) — Next.js 15 App Router with same-origin `/api/*` rewrite proxy
- **Backend:** Render Free Web Service (Docker, `512 MB` RAM, `0.1` CPU, ephemeral disk, idle spin-down)
- **PostgreSQL:** Neon Free Tier (TLS `sslmode=require`)
- **Redis:** Upstash Free Tier (TLS `rediss://`)

---

## 1. Architecture & Embedded Background Tasks

```mermaid
flowchart LR
    Browser["Parent / Admin Browser"] -->|HTTPS Same-Origin| Vercel["Vercel Next.js + /api/* Rewrite"]
    Vercel -->|Proxied REST & SSE| Render["Render Free Docker (FastAPI + LightGBM V2 + SimRunner + Embedded Worker)"]
    Render -->|TLS postgresql+psycopg2| Neon[("Neon PostgreSQL")]
    Render -->|TLS rediss://| Upstash[("Upstash Redis")]
```

- **Docker Build (`backend/Dockerfile.render`):** Uses repository root `.` as build context, installs `libgomp1` + `backend/requirements.txt`, bakes all 5 pretrained LightGBM V2 files (`artifacts/models_v2/*`) into `/app/artifacts/models_v2`, and binds `uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}`.
- **Integrated Background Worker (`backend/app/workers/embedded.py`):** Enabled only when `ENABLE_EMBEDDED_WORKER=true`. Runs `monitor_gps_freshness_task()` and `process_outbox_task()` in-process every `EMBEDDED_WORKER_INTERVAL_SECONDS` (`10s` default) and `cleanup_inactive_trip_caches_task()` every `300s`, preserving GPS freshness updates, fallback ETAs, delay events, and notification retries without paying for separate Render background workers.
- **Local & VM Preservation:** `ENABLE_EMBEDDED_WORKER` defaults to `false`, so `docker-compose.yml` and `docker-compose.prod.yml` continue using dedicated `celery-worker` and `celery-beat` containers unchanged.

---

## 2. Same-Origin Auth, Cookies, CSRF & SSE (Vercel <-> Render)

- `frontend/next.config.ts` defines a conditional `/api/:path*` rewrite when `BACKEND_PROXY_URL` is set on Vercel.
- Setting `NEXT_PUBLIC_API_URL=""` (empty string) and `BACKEND_PROXY_URL=https://<your-render-service>.onrender.com` on Vercel keeps browser requests same-origin (`/api/v1/...`), so `HttpOnly` JWT cookies (`COOKIE_SECURE=true`, `COOKIE_SAMESITE=lax`) and `X-CSRF-Token` work reliably without third-party cookie blocking.
- **SSE Caveat:** Vercel serverless/edge rewrites enforce a streaming response timeout (typically 60s–300s); the frontend `EventSource` client automatically reconnects when a stream closes.

---

## 3. Environment Variables (Placeholders Only)

### Render Web Service (`backend/Dockerfile.render`, Root Context `.`)
| Variable | Placeholder / Value |
| :--- | :--- |
| `ENVIRONMENT` | `production` |
| `LOG_LEVEL` | `INFO` |
| `API_V1_PREFIX` | `/api/v1` |
| `DATABASE_URL` | `postgresql://user:password@ep-example.region.aws.neon.tech/neondb?sslmode=require` |
| `REDIS_URL` | `rediss://default:replace_with_upstash_token@example.upstash.io:6379` |
| `CORS_ORIGINS` | `https://your-app.vercel.app` |
| `JWT_SECRET_KEY` | `replace_with_64_char_random_hex_secret` |
| `JWT_ALGORITHM` | `HS256` |
| `JWT_ISSUER` | `ps10-bus-portal` |
| `JWT_AUDIENCE` | `ps10-bus-portal-users` |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | `15` |
| `REFRESH_TOKEN_EXPIRE_DAYS` | `7` |
| `COOKIE_SECURE` | `true` |
| `COOKIE_SAMESITE` | `lax` |
| `ENABLE_EMBEDDED_WORKER` | `true` |
| `EMBEDDED_WORKER_INTERVAL_SECONDS` | `10` |
| `ML_ARTIFACTS_DIR` | `/app/artifacts/models_v2` |
| `SEED_ADMIN_PASSWORD` | `replace_with_strong_demo_admin_password` |
| `SEED_PARENT_PASSWORD` | `replace_with_strong_demo_parent_password` |

### Vercel Frontend (`frontend` Root Directory)
| Variable | Placeholder / Value |
| :--- | :--- |
| `NEXT_PUBLIC_API_URL` | `` *(empty string for same-origin `/api/v1/*`)* |
| `BACKEND_PROXY_URL` | `https://your-render-service.onrender.com` |

---

## 4. Database Migration, Seeding & Model Verification

Run once from a local machine (or Render Shell if available) targeting Neon `DATABASE_URL`:
```bash
cd backend
DATABASE_URL="postgresql+psycopg2://user:password@ep-example.neon.tech/neondb?sslmode=require" alembic upgrade head
DATABASE_URL="postgresql+psycopg2://user:password@ep-example.neon.tech/neondb?sslmode=require" python -m app.core.seed
```
- No retraining is required: `OfflineEtaPredictor` loads `/app/artifacts/models_v2` baked into `Dockerfile.render` at startup (`GET /api/v1/health/ready` -> `ml_model: up`, `v2.0.0-e1.1`).

---

## 5. Free-Tier Operational Matrix & Limitations

### Can Operate on ₹0 Free Hosting
- Admin & parent authentication, RBAC, RLS, CSRF, and profile/deletion requests.
- Five simulated buses, morning/evening schedules, interactive GPS simulator, LightGBM V2 inference, historical fallback ETAs, Smart Journey View, Live Map, Journey Assistant, and notification outbox/SSE during active sessions.

### Cannot Operate Continuously / Unresolved Limitations
- **Idle Spin-Down & Cold Starts:** Render Free spins down after ~15 minutes of no inbound HTTP traffic; waking up takes ~30–50 seconds, and in-memory simulator state resets on spin-down (durable trips/GPS remain in Neon PostgreSQL).
- **Tight 512 MB RAM / 0.1 CPU Ceiling:** Single `uvicorn` worker + LightGBM V2 + embedded tasks (~180–230 MiB) fits, but heavy concurrent load tests (20-bus Locust) will hit 0.1 CPU throttling.
- **Upstash Free Command Quota:** Periodic 10s background polling consumes Redis commands while awake; leaving trips running continuously 24/7 can exhaust daily free command quotas.
- **No Persistent Local Disk:** Ephemeral container filesystem; all durable state must live in Neon PostgreSQL and Upstash Redis.
