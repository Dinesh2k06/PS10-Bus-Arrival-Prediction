# Parent Bus Arrival & Delay Prediction Portal (PS10 – Education)

An integrated web application providing school bus live tracking, stop-specific arrival predictions, delay notifications, and historical segment-speed ETA fallback during GPS connectivity failures using synthetic data and simulated GPS sources.

> **Current Status:** Phase III – Core Development · **Day 4 (Historical Dataset & LightGBM ETA Model)**

## Project Overview

- **Problem Statement:** PS10 – Education (Builstry Services Internship, AI-FSD Pathway)
- **Core Objective:** Deliver real-time (< 5s from GPS receipt) stop-specific ETAs via LightGBM regression, historical baseline fallback when GPS drops, delay alerts (> 5 minutes), and secure parent/admin portals.
- **Architecture:** Modular monolith backend (FastAPI) with PostgreSQL as the durable source of truth, Redis for caching/messaging/SSE distribution, and Next.js for the web UI.

## Implemented vs. Planned Functionality

### Implemented (Day 1)
- Modular repository structure (`frontend/`, `backend/`, `ml_training/`, `data/`, `artifacts/`, `infrastructure/`, `tests/`, `docs/`).
- Next.js 15 (TypeScript, App Router, Tailwind CSS, ESLint) minimal landing page displaying live Frontend, Backend, PostgreSQL, and Redis connectivity status.
- FastAPI modular backend with Pydantic settings, structured JSON logging, centralised error handling, development CORS, OpenAPI docs (`/docs`, `/redoc`, `/openapi.json`), `GET /api/v1/health`, and `GET /api/v1/health/ready`.
- SQLAlchemy engine/session setup, Alembic migration environment, and Redis client configuration.
- Dockerfiles for frontend & backend and `docker-compose.yml` for `frontend`, `backend`, `postgres`, and `redis` (with internal networking and non-exposed DB/Redis ports).

### Planned (Upcoming Days)
- **Database Schema & Security:** Full domain models, JWT + Argon2id HTTP-only cookie auth, CSRF, RBAC, resource-level access control, PostgreSQL Row-Level Security (RLS), access logs, and personal data deletion requests.
- **Synthetic Data & ML:** 500 historical simulated trips across 5 buses, 5 routes, and 5 stops/route; offline LightGBM regression training and historical segment-speed baseline.
- **Real-Time & Simulation:** Interactive GPS simulator (10s intervals), Celery + Celery Beat workers, deduplicated delay/arrival/completion events, and Server-Sent Events (SSE) parent updates.
- **Portals & Testing:** Parent & Admin portals (shadcn/ui, TanStack Query, React Hook Form, Zod, OpenAPI-generated client, Recharts, Leaflet/OpenStreetMap), E2E Playwright tests, Locust load tests (up to 20 buses), and Nginx reverse proxy.

## Approved Technology Stack

| Layer | Day 1 Installed | Planned for Later Stages |
| :--- | :--- | :--- |
| **Frontend** | Next.js `15.5.31`, React `19`, TypeScript `5`, Tailwind CSS `4`, ESLint `9` | shadcn/ui, TanStack Query, React Hook Form, Zod, OpenAPI TS client, Recharts, Leaflet, React Leaflet, OpenStreetMap |
| **Backend** | Python `3.10`, FastAPI `0.115.12`, Pydantic `2.11.4`, SQLAlchemy `2.0.40`, Alembic `1.15.2`, `psycopg2-binary`, `redis` | Argon2id (`argon2-cffi`), JWT (`PyJWT`), Celery, Celery Beat |
| **ML & Data** | — | NumPy, Pandas, Faker, Scikit-learn, LightGBM, Joblib |
| **Testing & Infra** | Pytest `8.3.5`, `httpx`, Docker `29.10.2`, Compose `v5.8.1` | Playwright, Locust, GitHub Actions, Nginx |

## Day 1 Verification Summary

- `docker compose up --build -d`: All 4 containers (`ps10-postgres`, `ps10-redis`, `ps10-backend`, `ps10-frontend`) running and `healthy`.
- PostgreSQL (`SELECT 1`) and Redis (`PING`) verified both directly and via `GET /api/v1/health/ready` (`200 OK`, `postgres: up`, `redis: up`).
- `GET /api/v1/health` (`200 OK`), `/docs` (`200 OK`), `/openapi.json` (`200 OK`), and `http://localhost:3000` (`200 OK`) verified.
- `pytest` (`5/5 passed`), `npm run lint` (0 errors/warnings), and `npm run build` passed.

## Local Development Setup

1. **Copy environment template:**
   ```bash
   cp .env.example .env
   ```
   Update `POSTGRES_USER` and `POSTGRES_PASSWORD` in `.env` with local development values.

2. **Start with Docker Compose (requires Docker Desktop):**
   ```bash
   docker compose up --build -d
   ```

3. **Access URLs:**
   - Frontend Landing Page: http://localhost:3000
   - Backend Health: http://localhost:8000/api/v1/health
   - Backend Readiness: http://localhost:8000/api/v1/health/ready
   - Swagger UI: http://localhost:8000/docs
   - ReDoc: http://localhost:8000/redoc

4. **Run Backend Unit Tests Locally:**
   ```bash
   cd backend
   python -m venv .venv
   # Activate venv, then:
   pip install -r requirements.txt
   pytest
   ```

5. **Run Frontend Lint & Build Locally:**
   ```bash
   cd frontend
   npm ci
   npm run lint
   npm run build
   ```

## Day 2 Additions & Verification Summary

- **Database & Migrations:** Implemented 18 SQLAlchemy 2.x models across Identity, Transportation, Trips, and Privacy/Audit, with Alembic revisions `d9fc0db58fd4` (initial schema) and `e1a4b2c3d4f5` (PostgreSQL RLS + restricted `ps10_app_runtime` role).
- **Synthetic Data:** `docker exec ps10-backend python -m app.core.seed` idempotently seeds 1 fictional school, 1 admin, 3 parents, 4 students, 5 buses, 5 routes, 25 pickup stops + 1 school stop, 10 schedules (morning & evening), and 8 student assignments.
- **Auth & Access Control:** JWT HTTP-only cookies, Argon2id (`argon2-cffi`), double-submit CSRF (`X-CSRF-Token`), Redis-backed login rate limiting, RBAC + resource-level checks, PostgreSQL RLS, `access_logs`, and `deletion_requests`.
- **Frontend:** Added `/login`, `/admin`, and `/parent` pages using React Hook Form, Zod, TanStack Query, and OpenAPI-generated TypeScript types (`src/lib/api-types.ts`).
- **Tests:** `17/17` backend `pytest` tests passed against isolated `ps10_bus_portal_test` PostgreSQL; frontend `tsc --noEmit`, `npm run lint`, and `npm run build` passed.

## Day 3 Additions & Verification Summary

- **GPS History & Validation:** Added `gps_records` table (Alembic `f2b8c9d0e1a2`) with composite `(trip_id, bus_id, school_id)` FK, unique `(trip_id, sequence_number)`, RLS policies, and `POST /api/v1/gps/ingest` authenticated via bus-scoped `DeviceCredential`.
- **Simulation Engine:** Added `GpsSimulationEngine` (`backend/app/simulator/engine.py`) and Redis-locked 10s `SimulatorRunner` supporting 5 concurrent buses, traffic conditions (`NORMAL`, `MODERATE`, `HEAVY`), stop dwell, pause/resume, GPS disconnect/buffering/reconnect, and synthetic test injection.
- **Redis & SSE Live Tracking:** Added atomic Lua-guarded `trip:latest_gps:{trip_id}` cache with PostgreSQL fallback, freshness classification (`LIVE`, `STALE`, `EXTENDED_OUTAGE`, `UNAVAILABLE`), and authenticated `GET /api/v1/parent/trips/{trip_id}/stream` (`225.34 ms` measured ingest-to-SSE latency).
- **Frontend:** Added `/admin/simulator` console and Leaflet/OpenStreetMap live tracking map (`LiveBusMap.tsx`) on `/parent`.
- **Tests:** `22/22` backend `pytest` tests passed against isolated `ps10_bus_portal_test`; frontend `tsc --noEmit`, `npm run lint`, and `npm run build` passed.

## Day 4 Additions & Verification Summary

- **500-Trip Historical Dataset:** Generated `500` synthetic trips (`147,034` raw GPS records; `141,649` accepted, `2,769` duplicates, `2,616` quarantined, `7,170` valid late) across `5` buses and `50` weekdays.
- **Leakage-Safe Split & Features:** Chronological `350 / 75 / 75` trip split (`394,362` rows, `14` features) using train-only/expanding segment statistics and shared `backend/app/ml/` contract.
- **Model Training & Evaluation:** Trained `LGBMRegressor` (`v1.0.0-day4`, `31.78s`, best iter `283`). Held-out test MAE improved by **`44.76%`** (`10.1341 min` baseline → `5.5977 min` LightGBM).
- **Database Schema:** Added `segment_statistics` and `model_versions` via Alembic (`a3b4c5d6e7f8`).
- **ML Pipeline Command:** `.\backend\.venv\Scripts\python.exe -m ml_training.run_pipeline`

## Documentation

- [docs/architecture.md](docs/architecture.md) — System architecture, layout, and roadmap
- [docs/database_schema.md](docs/database_schema.md) — 25-table logical schema & Mermaid ER diagram
- [docs/authentication.md](docs/authentication.md) — Login, refresh rotation, logout, and activation flow
- [docs/security.md](docs/security.md) — Argon2id, CSRF, RLS, and audit logging decisions
- [docs/api_contract.md](docs/api_contract.md) — Versioned REST endpoints (`/api/v1`)
- [docs/gps_simulator.md](docs/gps_simulator.md) — Simulation engine, traffic, dwell, and disconnect/reconnect
- [docs/gps_validation.md](docs/gps_validation.md) — Ingestion auth, thresholds, and duplicate/late handling
- [docs/realtime_tracking.md](docs/realtime_tracking.md) — Redis cache, freshness, SSE, and Leaflet map
- [docs/ml_pipeline.md](docs/ml_pipeline.md) — Offline ML pipeline & reproduction commands
- [docs/dataset_dictionary.md](docs/dataset_dictionary.md) — Raw and processed CSV schemas
- [docs/feature_engineering.md](docs/feature_engineering.md) — 14-feature contract & leakage prevention
- [docs/model_evaluation.md](docs/model_evaluation.md) — Baseline vs. LightGBM test metrics & charts
- [docs/gps_outage_prediction.md](docs/gps_outage_prediction.md) — Outage fallback & empirical uncertainty ranges


## Day 5: Intelligent ETA Integration & Notifications

- **25-Table Logical Schema Complete:** Added `eta_predictions`, `events`, `notifications`, and `event_outbox` (`b4c5d6e7f8a9`) with RLS on `notifications` and unique deduplication constraints.
- **Runtime ML & Fallback:** `RuntimeMlService` loads `v1.0.0-day4` LightGBM artifacts from `/app/artifacts/models` on startup, validates SHA-256 checksums, and falls back to `compute_baseline_remaining_time` during `STALE` (`30–120s`) and `EXTENDED_OUTAGE` (`120–600s`) GPS conditions.
- **Events & Celery Outbox:** Added `celery-worker` and `celery-beat` (`celery==5.4.0`, `kombu==5.4.2`) for 5-second freshness monitoring and transactional outbox notification delivery with 5s/15s/30s retries.
- **Parent & Admin Portals:** Added prominent `ParentArrivalCard` (`HH:MM:SS` countdown), `ParentNotificationCentre`, SSE `eta_update` / `notification_update`, and `/api/v1/admin/eta/overview`.
- **Verification:** `30/30` backend `pytest` tests passed, `5/5` ML `pytest` tests passed, `tsc --noEmit` (`0` errors), `npm run lint` (`0` errors/warnings), and all 6 Docker services running.


## Enhancement E1: Intelligent Journey Engine

- **Route Landmarks (26th Table):** Added `route_landmarks` (`d6e7f8a9b0c1`) with 2 synthetic demonstration landmarks per route, strictly separated from `RouteStop` and ML targets.
- **Intelligent Journey Engine & Assistant:** Added `SmartJourneyResponse` (`/api/v1/parent/trips/{trip_id}/journey`), deterministic `JourneyAssistant` (`/assistant/ask` with 7 quick intents + Tamil keys), SSE `journey_update`, synchronized IST current time (`HH:MM:SS`), and a minimal `Live Map` / `Journey View` toggle on `/parent`.


## Enhancement E1.1: Morning Depot, Smart Journey View Fix & LightGBM V2

- **Morning Route Correction:** Added synthetic central depot `STP-DEPOT` (`11.0285, 76.9515`, departure `07:05 IST`) and explicit `STP-SCHOOL` destination (`07:50 IST`) to `SCH-AM-01..05`, while preserving `SCH-PM-01..05` (`School -> Stop 5..1`).
- **ML Model V1 vs. V2:**
  - **V1 (`v1.0.0-day4`, archived in `artifacts/models_v1/`, `reports/ml_v1/`):** Baseline `10.1341 min`, LightGBM `5.5977 min` (`44.76%` improvement).
  - **V2 (`v2.0.0-e1.1`, active in `artifacts/models_v2/`, `reports/ml_v2/`):** 500 V2 trips (`197,196` GPS rows, `652,436` ML rows); Baseline `15.8406 min`, LightGBM `8.1930 min` (`48.28%` improvement).
- **Verification:** `35/35` backend tests + `5/5` ML tests = `40/40` passed; `tsc --noEmit` (`0`), `npm run lint` (`0`), all 6 Docker services running.


## Stage E2: Professional Parent Portal

- **Design System & App Shell:** Standardized `#2563EB` / `#F8FAFC` UI primitives (`frontend/src/components/ui.tsx`), redesigned `/login` with password visibility toggle, and added responsive `ParentAppShell` (desktop top nav + mobile bottom nav: Home, Journey, Notifications, Profile).
- **Animated Tracking & Localization:** Added `requestAnimationFrame` (`850ms`) verified-position animation with `prefers-reduced-motion` and GPS-outage freeze in `SmartJourneyView`, improved `LiveBusMap` with Recenter/Fit Route controls, and full English/Tamil (`EN` / `தமிழ்`) switching (`frontend/src/lib/i18n.ts`).
- **Verification:** `35/35` backend tests + `5/5` ML tests = `40/40` passed; `tsc --noEmit` (`0`), `npm run lint` (`0`), Docker `next build` succeeded, all 6 Docker services running.


## Stage E3 – Intelligent Transportation Control Centre & Student-Specific Notifications
- **Student-Specific Notifications**: Migration `e7f8a9b0c1d2` adds `student_ids`, `student_names`, `bus_code`, `direction`, `stop_name`, `expected_arrival`, and `delay_minutes` to `notifications`, with child & unread filters in `ParentNotificationCentre.tsx`.
- **Admin Control Centre**: Responsive `AdminAppShell`, DB-derived fleet KPIs (`/api/v1/admin/fleet/overview`), Leaflet `AdminFleetMap`, Bus Detail View reusing `SmartJourneyView`, Trip/Route/Schedule management with feasibility warnings, Offline & Runtime AI Monitoring, Event/Outbox retry, and 7 repeatable Demonstration Scenarios (`/api/v1/admin/simulator/scenarios/{scenario_name}`).
- **Verification**: 38/38 backend tests + 5/5 ML tests = **43/43 passed**; `tsc --noEmit`, `npm run lint`, and Docker production build passed; all 6 Docker services running.


## Stage E3.1 – Route-Specific Schedule Calibration
- **Calibration Service**: `backend/app/services/schedule_calibration.py` computes morning (backward from `07:50:00` school arrival) and evening (forward from `15:30:00` school departure) schedules using V2 training segment speeds, stop dwell, and configurable segment buffer.
- **Preview & Safe Approval**: Admin `Routes & Schedules` tab previews before/after schedules and requires explicit confirmation (`confirm_apply=true`) before updating future trips; active/completed trips and `trip_stops` snapshots remain untouched, and previous snapshots are archived in `schedule_calibration_audits`.
- **ML Validation**: Held-out V2 validation (`reports/ml_v2/calibration_validation_report.json`) confirmed `8.1330` min MAE under calibrated shifts vs `8.1930` min original (`15.8406` min baseline); V2 (`v2.0.0-e1.1`) retained without retraining.
- **Verification**: **47/47 automated tests passed** (42 backend + 5 ML); TypeScript, ESLint, and Docker production build passed.


## Stage E3.2 – GPS Recovery, Stop Reconciliation & ETA Lifecycle Correction
- **Stop Lifecycle Persistence**: Migration `a1b2c3d4e5f7` adds `lifecycle_status`, `passed_at`, and `reconciled_from_gps_outage` to `trip_stops`.
- **Chronological Reconciliation**: `backend/app/services/stop_reconciliation.py` processes `ACCEPTED` GPS history chronologically on every ingest/reconnect to confirm historical arrivals (`ARRIVED_CONFIRMED` with historical observation timestamp) or mark unconfirmed passed stops (`PASSED_UNCONFIRMED`) without fabricating `actual_arrival_at` or `ARRIVAL` events.
- **ETA Eligibility & UI**: `eta_service.py` skips LightGBM/baseline inference and suppresses delay flags for `ARRIVED_CONFIRMED` and `PASSED_UNCONFIRMED` stops; `ParentArrivalCard.tsx`, `SmartJourneyView.tsx`, `assistant_service.py`, and `parent/page.tsx` SSE ordering prevent any countdown for passed stops.
- **Verification**: **50/50 automated tests passed** (45 backend + 5 ML); TypeScript, ESLint, and Docker production build passed.


## Stage E3.3 – Intelligent Journey Notifications
- **Lifecycle Events**: Implemented `TRIP_STARTED`, `GET_READY` (`<= 10m`), `PROCEED_TO_STOP` (`<= 5m`), `BUS_NEARBY` (`<= 500m`), and `SCHOOL_ARRIVAL` alongside `DELAY`, `ARRIVAL`, `STOP_PASSED_UNCONFIRMED`, and evening `COMPLETION`.
- **Priority & Protection**: `BUS_NEARBY > PROCEED_TO_STOP > GET_READY` with `PREPARATION_SUPPRESSED` persistence, `uq_events_logical_id` fluctuation deduplication, and `GpsFreshness.LIVE` outage/replay gating.
- **UI & Verification**: Updated `ParentNotificationCentre.tsx` with distinct icons and EN/TA labels for all 9 notification types; **54/54 automated tests passed** (49 backend + 5 ML).
