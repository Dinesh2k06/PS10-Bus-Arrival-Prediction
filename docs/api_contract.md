# API Contract Summary (PS10 – Day 2)

Base URL: `/api/v1` · Interactive Docs: `/docs` (Swagger UI), `/redoc` (ReDoc), `/openapi.json`

## Health (Day 1 Preserved)
- `GET /api/v1/health` — Liveness probe (`200 OK`)
- `GET /api/v1/health/ready` — PostgreSQL + Redis readiness probe (`200 OK` / `503 Service Unavailable`)

## Authentication
- `POST /api/v1/auth/login` — Authenticate with email + password; sets HTTP-only cookies & returns `AuthStatusResponse`
- `POST /api/v1/auth/refresh` — Rotate refresh token (`X-CSRF-Token` required)
- `POST /api/v1/auth/logout` — Revoke server-side session & clear cookies (`X-CSRF-Token` required)
- `GET /api/v1/auth/me` — Return authenticated `UserProfileResponse`
- `POST /api/v1/auth/activate` — Activate admin-provisioned account using single-use token

## Admin (`ADMIN` role required)
- `GET /api/v1/admin/summary` — School fleet, route, stop, schedule, student, assignment, and pending deletion counts
- `GET /api/v1/admin/buses` — Paginated bus list (`limit`, `offset`)
- `GET /api/v1/admin/routes` — Paginated routes with ordered `route_stops`
- `GET /api/v1/admin/schedules` — Paginated schedules with `schedule_stops`
- `PATCH /api/v1/admin/schedules/{schedule_id}/stops/{stop_id}` — Edit `planned_arrival_time` (`X-CSRF-Token` required)
- `GET /api/v1/admin/assignments` — Paginated synthetic student assignments
- `POST /api/v1/admin/routes/import-csv` — Atomic validated CSV route/stop import (`X-CSRF-Token` required)
- `GET /api/v1/admin/access-logs` — Paginated school `access_logs`
- `GET /api/v1/admin/deletion-requests` — List school deletion requests
- `PATCH /api/v1/admin/deletion-requests/{request_id}` — Review deletion request (`X-CSRF-Token` required)

## Parent (`PARENT` role required)
- `GET /api/v1/parent/children` — List authorised children
- `GET /api/v1/parent/children/{student_id}` — Get one authorised child (`403` if unrelated)
- `GET /api/v1/parent/assignments` — List authorised children's transport assignments
- `GET /api/v1/parent/trips/active` — List authorised active trips (empty `[]` if none)
- `GET /api/v1/parent/trips/{trip_id}` — Get one authorised trip (`403` if unauthorised)
- `GET /api/v1/parent/trips/{trip_id}/context` — Route geometry, stops, scheduled arrival, and latest verified GPS
- `GET /api/v1/parent/trips/{trip_id}/stream` — Authenticated SSE stream (`snapshot`, `gps_update`, `freshness_update`, `trip_status`, `heartbeat`)
- `POST /api/v1/parent/deletion-requests` — Submit personal data deletion request (`X-CSRF-Token` required)
- `GET /api/v1/parent/deletion-requests` — List own deletion requests

## GPS Ingestion (`X-Device-Key` + `X-Device-Secret` required)
- `POST /api/v1/gps/ingest` — Validate, deduplicate, persist, cache, and broadcast GPS telemetry

## Admin Simulator (`ADMIN` role required; `X-CSRF-Token` on mutations)
- `GET /api/v1/admin/simulator/buses` — List 5 buses, schedules, internal sim state, and latest verified GPS
- `POST /api/v1/admin/simulator/trips/start` — Create & start simulated trip from schedule
- `POST /api/v1/admin/simulator/buses/{bus_id}/step` — Advance bus by 10s
- `PATCH /api/v1/admin/simulator/buses/{bus_id}/controls` — Pause/resume, speed, traffic, GPS connect/disconnect
- `POST /api/v1/admin/simulator/buses/{bus_id}/inject-test` — Inject controlled synthetic GPS test cases
- `POST /api/v1/admin/simulator/trips/{trip_id}/complete` — Complete active trip
- `POST /api/v1/admin/simulator/trips/{trip_id}/cancel` — Cancel active trip
- `GET /api/v1/admin/simulator/trips/{trip_id}/gps-history` — View recent `gps_records` and validation outcomes


## Stage E3 Control Centre Endpoints
- `GET /api/v1/admin/fleet/overview` – DB-derived fleet KPIs, bus live states, and recent events.
- `GET /api/v1/admin/buses/{bus_id}/detail` – Bus state, `SmartJourneyResponse`, and stop ETAs.
- `GET /api/v1/admin/trips` – Trip history filtered by status.
- `GET /api/v1/admin/routes/detail` & `GET /api/v1/admin/schedules/detail` – Route network details and schedule feasibility warnings.
- `GET /api/v1/admin/ai/offline-analytics` & `GET /api/v1/admin/ai/runtime-monitoring` – Offline V1/V2 evaluation and runtime ETA accuracy monitoring.
- `POST /api/v1/admin/outbox/{outbox_id}/retry` – Audited, idempotent outbox delivery retry (CSRF-protected).
- `POST /api/v1/admin/simulator/scenarios/{scenario_name}` – Repeatable demonstration scenarios (CSRF-protected, `confirm_override` safety check).
- `GET /api/v1/parent/notifications?unread_only=&student_id=` – Student-specific notifications with child and unread filters.


## Stage E3.1 Schedule Calibration Endpoints
- `GET /api/v1/admin/schedules/calibration-preview` – Preview route-specific morning/evening calibration without modifying schedules.
- `POST /api/v1/admin/schedules/calibration-apply` – Apply approved calibration to future trips (`confirm_apply=true`, CSRF-protected, audited).
- `GET /api/v1/admin/schedules/calibration-audits` – List historical schedule calibration audit snapshots.


## Stage E3.2 ETA & SSE Contract Additions
- `StopEtaPrediction` now includes `stop_lifecycle_status` (`UPCOMING | APPROACHING | ARRIVED_CONFIRMED | PASSED_UNCONFIRMED`), `eta_eligible` (bool), `passed_without_confirmation` (bool), `reconciled_from_gps_outage` (bool), and monotonic `state_revision` (int).
- SSE `eta_update` payload includes `state_revision` to prevent stale out-of-order updates from restoring countdowns for resolved stops.


## Stage E3.3 Notification Types
- `GET /api/v1/parent/notifications` now returns `TRIP_STARTED`, `GET_READY`, `PROCEED_TO_STOP`, `BUS_NEARBY`, `DELAY`, `ARRIVAL`, `STOP_PASSED_UNCONFIRMED`, `SCHOOL_ARRIVAL`, and `COMPLETION` with student-specific context.
