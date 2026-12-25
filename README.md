# RouteNexa — Parent Bus Arrival & Delay Prediction Portal (PS10 – Education)

**Smarter Journeys. Safer Connections.**  
An integrated AI-powered full-stack web application providing school bus live tracking, stop-specific arrival predictions, intelligent journey lifecycle notifications, and historical segment-speed ETA fallback during GPS connectivity failures using synthetic data and simulated GPS sources.

> **Production Targets:** Frontend `https://routenexa.vercel.app` · Backend `https://ps10-backend.onrender.com`  
> **Current Status:** Phase III – Core Development · **Stage E5.1 Rebranded to RouteNexa** (`61/61` automated tests passing; Playwright E2E, Locust 20-bus load testing, and Nginx VM configuration remain pending)

---

## Project Overview & Problem Statement

- **Problem Statement:** PS10 – Education (Builstry Services Internship, AI-FSD Pathway)
- **Core Objective:** Deliver real-time (`< 5s` from GPS receipt) stop-specific ETAs via LightGBM regression, reliable historical segment-speed fallback during GPS outages, delay alerts (`> 5 minutes`), and role-scoped Parent and Admin portals.
- **Synthetic Data Disclaimer:** All schools, students, parents, routes (Coimbatore-area coordinates), landmarks, schedules, and GPS telemetry in this repository are **100% synthetic**. No real student, parent, or school records are used.

---

## Key Features

- **Parent Portal (`/parent`):**
  - Synchronized IST clock & dynamic `HH:MM:SS` ETA countdown (`ParentArrivalCard`).
  - **Smart Journey View** (linear railway-style timeline with smooth verified-GPS bus animation, depot/school endpoints, 5 pickup/drop-off stops, and synthetic landmarks) + **Live Map** (Leaflet + OpenStreetMap).
  - **Intelligent Journey Assistant** (deterministic rule-based Q&A with 7 quick intents, English & Tamil).
  - **Student-Specific Notification Centre** (`TRIP_STARTED`, `GET_READY`, `PROCEED_TO_STOP`, `BUS_NEARBY`, `DELAY`, `ARRIVAL`, `STOP_PASSED_UNCONFIRMED`, `SCHOOL_ARRIVAL`, `COMPLETION`) with child/unread filters and EN/TA badges.
  - Multi-child selector, personal data deletion requests, and single-flight JWT refresh + SSE live updates.
- **Admin Transportation Control Centre (`/admin` & `/admin/simulator`):**
  - **Fleet Overview & All-Bus Live Map** with database-derived KPIs and bus detail inspection.
  - **GPS Simulator & 7 Demonstration Scenarios** (10-second updates, `NORMAL`/`MODERATE`/`HEAVY` traffic, stop dwell `30–120s`, GPS disconnect/buffer/reconnect, `DEMONSTRATION` and `REAL_TIME` modes).
  - **GPS Recovery & Stop Reconciliation (`E3.2`):** Chronological reconciliation of buffered GPS history, historical arrival confirmation, `PASSED_UNCONFIRMED` lifecycle state, and ETA suppression for passed/confirmed stops.
  - **Route-Specific Schedule Calibration (`E3.1`):** Preview-mode morning backward and evening forward schedule recommendations with explicit admin confirmation and audit snapshots (`schedule_calibration_audits`).
  - **AI & Event Monitoring:** Offline V1/V2 model evaluation analytics, runtime ETA accuracy monitoring, transactional outbox status, and audited retry controls.
- **Security & Privacy:** Argon2id password hashing, HTTP-only JWT cookies with refresh rotation, double-submit CSRF protection, Redis login rate limiting, RBAC, resource-level access control, PostgreSQL Row-Level Security (RLS), and `access_logs`.

---

## System Architecture

```mermaid
flowchart LR
    Sim["GPS Simulator / Device Auth"] -->|POST /api/v1/gps/ingest| API["FastAPI Modular Monolith"]
    API -->|Durable History & RLS| PG[("PostgreSQL 16")]
    API -->|Latest GPS, ETA Cache & Pub/Sub| Redis[("Redis 7")]
    API -->|In-Process Inference| ML["LightGBM V2 + Baseline Fallback"]
    Beat["Celery Beat / Worker"] -->|Freshness & Outbox Retries| PG
    Beat -->|SSE Events| Redis
    API -->|SSE Stream + REST| UI["Next.js 15 Parent & Admin Portals"]
```

---

## Approved Technology Stack

| Layer | Technologies |
| :--- | :--- |
| **Frontend** | Next.js `15.5.31` (App Router), React `19`, TypeScript `5`, Tailwind CSS `4`, TanStack Query, React Hook Form, Zod, OpenAPI TS types, Leaflet, React Leaflet, OpenStreetMap, Lucide Icons |
| **Backend** | Python `3.10`, FastAPI `0.115.12`, Pydantic `2.11.4`, SQLAlchemy `2.0.40`, Alembic `1.15.2`, Celery `5.4.0` |
| **Data & Real-Time** | PostgreSQL `16`, Redis `7`, Server-Sent Events (SSE) |
| **AI / ML** | NumPy `1.26.4`, Pandas `2.2.3`, Scikit-learn `1.6.1`, LightGBM `4.6.0`, Joblib `1.4.2`, Faker, Matplotlib |
| **Security** | JWT (`PyJWT`), Argon2id (`argon2-cffi`), HTTP-only cookies, CSRF double-submit, PostgreSQL RLS |
| **Testing & Infra** | Pytest `8.3.5`, Docker, Docker Compose (Playwright, Locust, and Nginx pending) |

---

## Repository Structure

```text
PS10-BusArrival/
├── backend/
│   ├── app/
│   │   ├── api/v1/endpoints/   # Auth, parent, admin, simulator, GPS, health
│   │   ├── core/               # Config, DB, Redis, security, seed, audit
│   │   ├── ml/                 # Feature contract, baseline, runtime ML loader
│   │   ├── models/             # 26 SQLAlchemy 2.x models
│   │   ├── schemas/            # Pydantic request/response contracts
│   │   ├── services/           # GPS ingest, reconciliation, ETA, events, calibration
│   │   ├── simulator/          # Deterministic GPS simulation engine
│   │   └── workers/            # Celery tasks & Beat schedule
│   ├── migrations/             # Alembic migrations (26 tables + RLS)
│   └── tests/                  # 49 backend integration & regression tests
├── frontend/                   # Next.js 15 App Router application
├── ml_training/                # Offline 500-trip dataset generation, training & evaluation
├── artifacts/                  # Tracked V2 LightGBM runtime artifacts (models_v2/); V1 & joblib binaries gitignored
├── data/                       # Small CSV fixtures (gitignored large generated CSVs)
├── reports/                    # Evaluation charts & JSON summaries
├── docs/                       # Architecture, schema, API, security & verification docs
└── docker-compose.yml          # 6-service local stack (postgres, redis, backend, frontend, celery-worker, celery-beat)
```

---

## Reproducible Local Setup (Docker Compose)

1. **Clone the repository and create your local `.env`:**
   ```bash
   cp .env.example .env
   ```
   Edit `.env` and set local development values for `POSTGRES_USER`, `POSTGRES_PASSWORD`, `JWT_SECRET_KEY` (32+ chars), `SEED_ADMIN_PASSWORD`, and `SEED_PARENT_PASSWORD`. Never commit `.env`.

2. **Build and start all 6 Docker services:**
   ```bash
   docker compose up --build -d
   ```

3. **Apply database migrations and seed synthetic data:**
   ```bash
   docker exec ps10-backend alembic upgrade head
   docker exec ps10-backend python -m app.core.seed
   ```

4. **Verify LightGBM V2 runtime readiness (no retraining required):**
   > The trained LightGBM V2 native booster and schemas (`artifacts/models_v2/lgbm_eta_model.txt`, `metadata.json`, `feature_schema.json`, `segment_statistics.json`, `uncertainty_ranges.json`) are included in the repository and mounted read-only into `ps10-backend` and `ps10-celery-worker`.
   ```bash
   curl http://127.0.0.1:8000/api/v1/health/ready
   ```
   Confirm `"ml_model": {"status": "up", "detail": "v2.0.0-e1.1"}`.

   *(Optional)* To register `ModelVersion` and `SegmentStatistic` rows in PostgreSQL from a local Python venv (or retrain from scratch):
   ```bash
   python -m venv backend/.venv
   # Activate backend/.venv, install backend/requirements.txt, then:
   python -m ml_training.training.register_artifacts --artifacts-dir artifacts/models_v2 --reports-dir reports/ml_v2
   # Or full offline dataset generation + V2 retraining:
   # python -m ml_training.run_pipeline_v2
   ```

5. **Access URLs:**
   - **Web Portal:** http://localhost:3000 (sign in with seeded demo accounts configured in `.env`)
   - **Backend Health / Readiness:** http://localhost:8000/api/v1/health & http://localhost:8000/api/v1/health/ready
   - **OpenAPI / Swagger UI:** http://localhost:8000/docs

---

## ML Evaluation Results (Synthetic Held-Out Test Splits)

| Model | Configuration | Baseline MAE | LightGBM MAE | MAE Improvement |
| :--- | :--- | ---: | ---: | ---: |
| **V1 (`v1.0.0-day4`)** | Pre-depot 5-stop routes (`75` test trips) | `10.1341` min | `5.5977` min | `44.76%` |
| **V2 (`v2.0.0-e1.1`)** | Depot-origin morning + evening routes (`95,203` test rows) | `15.8406` min | `8.1930` min | `48.28%` |
| **V2 Under E3.1 Calibration Shift** | Held-out V2 test set with calibrated clock/deviation shift | `15.8406` min | `8.1330` min | `48.66%` |

---

## Testing Instructions

- **Backend Integration & Regression Suite (`49` tests, inside Docker against `ps10_bus_portal_test`):**
  ```bash
  docker exec ps10-backend sh -c 'DATABASE_URL="postgresql+psycopg2://${POSTGRES_USER}:${POSTGRES_PASSWORD}@postgres:5432/ps10_bus_portal_test" alembic upgrade head && TEST_DATABASE_URL="postgresql+psycopg2://${POSTGRES_USER}:${POSTGRES_PASSWORD}@postgres:5432/ps10_bus_portal_test" pytest -v'
  ```
- **ML Pipeline Suite (`5` tests):**
  ```bash
  python -m pytest ml_training/tests/test_ml_pipeline.py -v
  ```
- **Frontend TypeScript, ESLint & Build:**
  ```bash
  cd frontend
  npm ci
  npx tsc --noEmit
  npm run lint
  npm run build
  ```

---

## Known Limitations & Pending Work

- Synthetic Coimbatore coordinates, speeds, and dwell assumptions (`30–120s`) do not represent verified real-world road conditions.
- E3.1 calibrated schedules remain in preview mode in `/admin` until explicitly applied by an administrator.
- End-to-end Playwright browser automation, Locust 20-bus load testing, and Nginx reverse-proxy deployment are planned for upcoming stages and have **not** yet been executed.

---

## Documentation Index

- [docs/architecture.md](docs/architecture.md) · [docs/database_schema.md](docs/database_schema.md) · [docs/api_contract.md](docs/api_contract.md) · [docs/security.md](docs/security.md)
- [docs/ml_pipeline.md](docs/ml_pipeline.md) · [docs/model_evaluation.md](docs/model_evaluation.md) · [docs/schedule_calibration.md](docs/schedule_calibration.md) · [docs/schedule_ml_compatibility.md](docs/schedule_ml_compatibility.md)
- [docs/gps_recovery_reconciliation.md](docs/gps_recovery_reconciliation.md) · [docs/stop_lifecycle.md](docs/stop_lifecycle.md) · [docs/intelligent_journey_notifications.md](docs/intelligent_journey_notifications.md) · [docs/e3_3_verification.md](docs/e3_3_verification.md)
- [docs/deployment/cloud_readiness_audit.md](docs/deployment/cloud_readiness_audit.md) · [docs/deployment/repository_audit.md](docs/deployment/repository_audit.md) · [docs/deployment/production_verification.md](docs/deployment/production_verification.md) · [docs/deployment/deployment_checklist.md](docs/deployment/deployment_checklist.md)


## Stage E3.4 & E5.1 – RouteNexa Frontend & UX Transformation
- **Design System & Themes**: Implemented 60-30-10 (`#F8FAFC`, `#163D91`, `#2563EB`) CSS variables, light/dark/system `ThemeProvider` without hydration flash, `ToastProvider`, `ConfirmationDialog`, `SearchInput`, and **RouteNexa** vector branding (`Ps10Logo.tsx`, `favicon.svg`).
- **Parent & Admin UX**: Redesigned `/login` (desktop split + mobile), added notification type filter & date grouping (`Today`/`Earlier`), accessible SVG AI evaluation charts (`AiEvaluationCharts.tsx`), fleet search, and WCAG 2.2 AA focus/skip-link/reduced-motion support.
- **Verification**: **54/54 automated tests passed** (49 backend + 5 ML); `tsc --noEmit`, `npm run lint` (0 warnings), Docker `next build`, and `/api/v1/health/ready` (`200 OK`) all passed.
