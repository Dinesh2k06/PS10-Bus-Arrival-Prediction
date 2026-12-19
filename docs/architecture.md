# System Architecture & Roadmap (PS10 – Education)

## 1. System Architecture (Implemented vs. Planned)

```mermaid
flowchart LR
    Browser["Browser (Next.js App Router)"] -->|HTTP / SSE localhost:8000| Backend["FastAPI Modular Monolith"]
    Backend -->|SQLAlchemy / Alembic| Postgres[("PostgreSQL (Source of Truth)")]
    Backend -->|Cache & Pub/Sub| Redis[("Redis")]

    subgraph Planned ["Planned (Later Stages)"]
        Celery["Celery + Celery Beat"] -->|Tasks| Redis
        Backend -->|Internal Inference| LightGBM["LightGBM Model (.joblib)"]
        Nginx["Nginx Reverse Proxy"] --> Browser
        Nginx --> Backend
    end
```

## 2. Repository Structure

```text
PS10-BusArrival/
├── frontend/                 # Next.js (TypeScript, App Router, Tailwind CSS)
├── backend/
│   ├── app/
│   │   ├── api/v1/           # Versioned REST endpoints
│   │   ├── core/             # Config, logging, DB, Redis, exceptions
│   │   ├── models/           # SQLAlchemy ORM models (planned)
│   │   ├── schemas/          # Pydantic request/response schemas
│   │   ├── repositories/     # Data access layer (planned)
│   │   ├── services/         # Business logic (planned)
│   │   ├── simulator/        # GPS simulator logic (planned)
│   │   ├── ml/               # Runtime ML inference (planned)
│   │   └── workers/          # Celery tasks (planned)
│   ├── migrations/           # Alembic environment & versions
│   └── tests/                # Backend unit & API tests
├── ml_training/              # Offline feature engineering, training, evaluation
├── data/                     # Raw, processed, and fixture datasets
├── artifacts/models/         # Saved .joblib models (gitignored)
├── infrastructure/           # Nginx & deployment configs (planned)
├── tests/                    # Integration, E2E (Playwright), Load (Locust)
├── reports/                  # Test & evaluation reports
├── docs/                     # Architecture & design docs
└── .github/workflows/        # CI/CD pipelines (planned)
```

## 3. Implementation Roadmap

1. **Day 1 (Current):** Project foundation, Docker Compose skeleton, FastAPI health/readiness, Next.js status landing page.
2. **Phase III – Data & Auth:** PostgreSQL schema, Alembic migrations, JWT + Argon2id HTTP-only cookies, CSRF, RBAC, PostgreSQL RLS.
3. **Phase III – Synthetic Data & ML:** 500 simulated trips, feature engineering, LightGBM training, historical segment-speed fallback.
4. **Phase III – Real-Time & Portals:** Interactive GPS simulator, Celery/Beat, SSE live updates, Parent & Admin portals.
5. **Phase IV – Verification & Load Testing:** Playwright E2E, Locust load tests (20 buses), Nginx configuration, CI/CD.

## 4. Known Limitations (Day 3)
- Automated headless browser inspection via Chrome DevTools requires enabling Chrome remote debugging (`chrome://inspect/#remote-debugging`), so live Leaflet map rendering in Chrome should be confirmed manually at `http://127.0.0.1:3000/parent`.
- 500 historical trips, LightGBM ETA inference, historical segment-speed fallback, deduplicated delay/arrival notifications, Celery/Beat, and Nginx TLS termination are deferred to Days 4–5.
