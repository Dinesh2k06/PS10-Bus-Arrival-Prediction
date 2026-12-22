# Day 1 Learning Journal – PS10 Project Foundation

## Day 1 Learning Objectives
1. Understand why a **modular monolith** is preferred over microservices for an internship-scale real-time ML portal.
2. Distinguish **liveness** (`/api/v1/health`) from **readiness** (`/api/v1/health/ready`) probes.
3. Understand **Docker internal networking** vs. **browser-accessible URLs** (`postgres`/`redis` service names inside Docker vs. `http://localhost:8000` in `NEXT_PUBLIC_API_URL`).
4. Learn how **environment-based configuration** (`pydantic-settings`) and **Alembic** keep credentials out of source control.

## Key Architectural Decisions & Rationale

- **Modular Monolith Backend:** All domain modules (`api`, `models`, `schemas`, `repositories`, `services`, `simulator`, `ml`, `workers`) live in one FastAPI codebase. This avoids distributed-system overhead while keeping clear module boundaries.
- **Liveness vs. Readiness:** `/api/v1/health` only checks if FastAPI is alive; `/api/v1/health/ready` actively runs `SELECT 1` on PostgreSQL and `PING` on Redis, returning `503 Service Unavailable` if either is down.
- **Security by Default:** PostgreSQL and Redis are attached only to the internal Docker bridge network (`ps10_internal`) with no public `ports:` exposure.
- **Offline Training vs. Runtime Inference:** `ml_training/` is separated from `backend/app/ml/` so model training never slows down or destabilizes the live API server.

## Day 1 Reflections & Fixes Applied
- **Docker BuildKit TLS & Pre-pulling:** `docker compose build` initially hit an `x509: certificate signed by unknown authority` TLS error in BuildKit metadata lookup. Pre-pulling `python:3.10-slim` and `node:22-alpine` via `docker pull` resolved it and allowed both images to build cleanly.
- **`pydantic-settings` `NoDecode` for Comma-Separated Lists:** Typing `CORS_ORIGINS` as `list[str]` caused `EnvSettingsSource` to attempt JSON decoding on `.env` comma-separated values before the `@field_validator` ran. Annotating it with `Annotated[list[str], NoDecode]` fixed container startup cleanly.
- **Security Patching:** Upgraded `next` and `eslint-config-next` from `15.3.2` to `15.5.31` to resolve critical Next.js vulnerabilities, then re-verified `npm run lint`, `npm run build`, and Docker image builds.
- **Final Verification:** All 4 Docker services (`ps10-postgres`, `ps10-redis`, `ps10-backend`, `ps10-frontend`) are `healthy`, `GET /api/v1/health` and `GET /api/v1/health/ready` return `200 OK`, and `pytest` passes `5/5` tests.

# Day 2 Learning Journal – Database & Authentication

- **Composite Foreign Keys for Multi-Tenancy:** Adding `(id, school_id)` unique constraints and composite FKs on `student_assignments` and `parent_student_links` prevents cross-school data mixing at the database level.
- **PostgreSQL RLS with Connection Pooling:** Using `set_config('app.current_*', ..., true)` (`SET LOCAL`) binds security context strictly to the active transaction so pooled connections never leak another user's identity.
- **RFC 2606 Test Domains:** `email-validator` rejects `.local` (reserved for mDNS), whereas `.example` (`@ps10-demo.example`) is standards-compliant for synthetic/test accounts.

# Day 3 Learning Journal – GPS Simulation & Live Tracking

- **Atomic Redis Cache Ordering:** Using a Redis Lua script comparing `(recorded_at_ms, sequence_number)` prevents late or out-of-order GPS packets from overwriting a newer verified bus location.
- **Chronological Neighbor Jump Checks:** Comparing late historical observations against both `prev_rec` and `next_rec` in `gps_records` lets valid delayed packets enter history without triggering false jump quarantines.
- **SameSite & Hostname Alignment:** Keeping `127.0.0.1` vs `localhost` aligned between the browser and FastAPI ensures `SameSite=lax` HTTP-only cookies and `EventSource(..., { withCredentials: true })` work reliably.

# Day 4 Learning Journal – Historical Dataset & LightGBM ETA

- **Chronological Split vs. Random Row Split:** Splitting individual GPS rows randomly leaks the same trip's speed and traffic into both train and test. Splitting whole trips chronologically (`350 / 75 / 75`) simulates real deployment on unseen future days.
- **Training-Serving Skew Prevention:** Putting `FEATURE_COLUMNS`, `project_gps_onto_route`, and `compute_baseline_remaining_time` in `backend/app/ml/` guarantees offline training and Day 5 runtime inference compute identical features.
- **Receipt-Time Causality:** Checking `receipt_timestamp <= prediction_time` ensures delayed GPS packets never leak into historical predictions that occurred before those packets arrived.


## Day 5: Intelligent ETA Integration, Events & Reliable Notifications (2026-12-20)

- **Key Concepts Applied:** Training-serving parity (`build_runtime_feature_row`), observation-anchored ETA fallback, geofence + two-observation arrival verification, transactional outbox with `SKIP LOCKED` + exponential retry (`5s`, `15s`, `30s`), and idempotent logical event keys (`uq_events_logical_id`, `uq_notifications_event_recipient`).
- **Verification:** `30/30` backend tests, `5/5` ML tests, frontend TypeScript/ESLint/build, and all 6 Docker services (`postgres`, `redis`, `backend`, `frontend`, `celery-worker`, `celery-beat`) verified.


## Enhancement E1: Intelligent Journey Engine & Smart Linear Tracking (2026-12-20)

- **Key Concepts Applied:** Directional route projection with backward-jump continuity (`300m` tolerance), separation of non-dwell `route_landmarks` from ML-targeted `route_stops`, deterministic rule-based assistant state machine with GPS freshness gating, and client-side IST clock synchronization (`Date.now() + clockOffsetMs`).


## Enhancement E1.1: Morning Depot, Smart Journey View & LightGBM V2 (2026-12-20)

- **Key Lesson:** Changing route geometry (adding `STP-DEPOT` before Stop 1) shifts segment indices and cumulative distances, requiring a versioned V2 dataset and model (`v2.0.0-e1.1`) while archiving V1 (`v1.0.0-day4`) separately.
- **Verification:** `40/40` automated tests (`35` backend + `5` ML), frontend TypeScript/ESLint/Docker build, and `/api/v1/health/ready` (`ml_model: up v2.0.0-e1.1`) verified.


## Stage E2: Professional Parent Portal & Animated Smart Journey View (2026-12-20)

- **Key Concepts Applied:** `requestAnimationFrame` interpolation strictly bounded to verified GPS observations, `ResizeObserver` timeline positioning, `aria-live="off"` for 1-second timers, mobile-first responsive app shell, and zero-token-leak `localStorage` locale persistence (`ps10_locale`).


## Stage E3 – Intelligent Transportation Control Centre (December 20, 2026)
- **Root Cause Fixed**: `event_service.py` previously discarded student names when resolving parent recipients, causing notifications to omit the child's name. Fixed via `_authorised_parent_students_for_event` while preserving `uq_notifications_event_recipient` deduplication and cross-parent isolation.
- **Control Centre Architecture**: Built `admin_monitoring.py`, `demo_scenarios.py`, `AdminAppShell.tsx`, `AdminFleetMap.tsx`, and upgraded `/admin` + `/admin/simulator`.
- **Verification**: 43/43 automated tests passed (38 backend + 5 ML), TypeScript/ESLint/Next.js build passed, 6 Docker services verified.


## Stage E3.1 – Route-Specific Schedule Calibration (December 21, 2026)
- **Route Audit Findings**: `SCH-AM-02` (14.87 km Seg 0 requiring 89.2 km/h), `SCH-AM-04` (12.27 km Seg 0 requiring 73.6 km/h), `SCH-AM-05` (Seg 0 43.9 km/h, Seg 2 44.4 km/h), and `SCH-PM-05` (Seg 3 44.4 km/h) had unrealistic windows under uniform 10-min/7-min allocations.
- **V2 Retention Verified**: Held-out V2 test validation under calibrated morning departure clock (`06:xx` IST, still `MORNING_PEAK`) and `schedule_deviation_sec` shift yielded `8.1330` min MAE vs `8.1930` min original (`15.8406` min baseline), confirming V2 compatibility without V3 retraining.
- **Verification**: 42/42 backend tests + 5/5 ML tests = 47/47 passed.


## Stage E3.2 – GPS Recovery & Stop Reconciliation (December 21, 2026)
- **Root Cause**: `gps_ingest.py` required `freshness == LIVE` for arrival confirmation, and `eta_service.py` only checked `actual_arrival_at is not None`, causing passed stops after GPS outages to continue receiving increasing LightGBM ETAs and countdowns.
- **Fix**: Implemented chronological `ACCEPTED` GPS history reconciliation (`stop_reconciliation.py`), persistent `trip_stops.lifecycle_status`, `eta_eligible` enforcement, monotonic `state_revision` SSE guards, and distinct `PASSED_UNCONFIRMED` UI/assistant/notification states.
- **Verification**: 45/45 backend tests + 5/5 ML tests = 50/50 passed.


## Stage E3.3 – Intelligent Journey Notifications (December 21, 2026)
- **Architecture**: Built `backend/app/services/journey_notifications.py` reusing `TripEvent`, `EventOutbox`, Celery worker/beat, Redis SSE, and `Notification` deduplication without extra DB migrations.
- **Verification**: 49/49 backend tests + 5/5 ML tests = 54/54 passed; TypeScript, ESLint, and Docker production build passed.


## Stage E3.4 – PS10 Transit Frontend & UX Transformation (December 21, 2026)
- **Design System & Dark Mode**: Centralized `:root` and `.dark` tokens in `globals.css` with pre-hydration `THEME_INIT_SCRIPT` in `layout.tsx`, `ThemeProvider`, `ToastProvider`, and `Ps10Logo`.
- **Verification**: 49/49 backend tests + 5/5 ML tests = 54/54 passed; `tsc --noEmit`, `npm run lint` (0 warnings/errors), Docker `next build`, and all 6 Docker services verified.


## Stage E3.4.1 – Dark Mode Correction & Intelligent Live Map (December 21, 2026)
- **Dark-Mode Contrast Fixes**: Resolved white-on-white and light-only surface/text/input/button defects across `JourneyAssistantPanel.tsx`, `ParentArrivalCard.tsx`, `ParentNotificationCentre.tsx`, `SmartJourneyView.tsx`, `parent/page.tsx`, `admin/page.tsx`, `admin/simulator/page.tsx`, and Leaflet popup/zoom CSS in `globals.css`.
- **Live Map & Fleet Map Enhancements**: Added shared SVG `DivIcon` builders (`frontend/src/lib/map-icons.ts`) with distinct Live/Stopped/Delayed/Stale/Unavailable bus markers, Depot/School/Stop/Landmark icons, travelled vs remaining polylines, info overlay, collapsible Legend, and Expand/Collapse view (`docs/live_map_design.md`).
- **Verification**: 49/49 backend tests + 5/5 ML tests = 54/54 passed; `tsc --noEmit`, `npm run lint` (0 warnings/errors), Docker `next build`, and all 6 Docker services verified.


## Stage E3.4.2 – Final Dark Mode Conditional State Correction (December 21, 2026)
- **Root Cause**: Early-return branches in `ParentArrivalCard.tsx` (`tripCancelled`, `tripCompleted`, `!hasActiveTrip`, `ARRIVED_CONFIRMED`) still used light-only tinted backgrounds (`bg-emerald-50/60`, `bg-red-50/50`) and `#0F172A`/`#64748B` text without `dark:` overrides, causing dark text on light-tinted or dark cards.
- **Fixes**: Added full `dark:` surface, border, primary (`#F1F5F9`), secondary (`#CBD5E1`), and muted (`#94A3B8`) classes to all `ParentArrivalCard.tsx` branches, plus remaining light-only elements in `parent/page.tsx`, `admin/page.tsx`, `page.tsx`, and `SmartJourneyView.tsx`.
- **Verification**: 49/49 backend tests + 5/5 ML tests = 54/54 passed; `tsc --noEmit`, `npm run lint` (0 warnings/errors), Docker `next build`, and all 6 Docker services verified.


## Stage E3.4.3 – Live Map Route Progress Visualization Correction (December 22, 2026)
- **Root Cause**: `splitPolylineAtPosition` in `LiveBusMap.tsx` selected the nearest route *vertex* (`bestIdx`) instead of projecting onto the nearest route *segment*. On long Depot → Stop 1 segments (`5.48–14.87 km`), passing the midpoint snapped `bestIdx` to Stop 1, colouring the entire Depot → Stop 1 segment grey (`#64748B`) and skipping Stop 1 in the blue remaining polyline.
- **Fix**: Extracted segment-level orthogonal projection and monotonic route splitting into `frontend/src/lib/route-progress.ts`, wired it into `LiveBusMap.tsx` with `#94A3B8` dashed travelled / `#2563EB` solid untravelled polylines, out-of-order GPS timestamp filtering, and completed-trip handling.
- **Verification**: 50/50 backend tests + 5/5 ML tests + 6/6 frontend `route-progress` unit tests passed; `tsc --noEmit`, `npm run lint` (0 warnings/errors), Docker `next build`, and all 6 Docker services verified.
