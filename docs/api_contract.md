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
- `POST /api/v1/parent/deletion-requests` — Submit personal data deletion request (`X-CSRF-Token` required)
- `GET /api/v1/parent/deletion-requests` — List own deletion requests
