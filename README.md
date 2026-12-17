# Parent Bus Arrival & Delay Prediction Portal (PS10 – Education)

An integrated web application providing school bus live tracking, stop-specific arrival predictions, delay notifications, and historical segment-speed ETA fallback during GPS connectivity failures using synthetic data and simulated GPS sources.

> **Current Status:** Phase III – Core Development · **Day 1 (Project Foundation)**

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

## Documentation

See [docs/architecture.md](docs/architecture.md) for the system architecture diagram, repository layout, roadmap, and known limitations.
