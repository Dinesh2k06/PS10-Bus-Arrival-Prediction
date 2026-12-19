# Security Architecture & Decisions (PS10 – Day 2)

## 1. Password & Token Security
- **Argon2id:** Used via `argon2-cffi` for all user password hashes.
- **Hashed Secrets at Rest:** Refresh tokens, CSRF tokens, activation tokens, and simulator `device_credentials` secrets are stored as SHA-256 digests (`hash_token`), never in plaintext.
- **Zero Secret Leakage:** Pydantic response schemas (`UserProfileResponse`) explicitly exclude `password_hash` and token fields.

## 2. CSRF & Cookie Security
- State-changing endpoints (`POST`, `PUT`, `PATCH`, `DELETE`) enforce double-submit CSRF validation (`X-CSRF-Token` header == `ps10_csrf_token` cookie == session `csrf_token_hash`).
- `COOKIE_SECURE=false` is permitted **only** for explicit `localhost` HTTP development; HTTPS deployments must set `COOKIE_SECURE=true`.
- Host ports in `docker-compose.yml` are bound strictly to `127.0.0.1:3000` and `127.0.0.1:8000`, while PostgreSQL and Redis remain internal to `ps10_internal`.

## 3. Multi-Layer Authorisation & PostgreSQL RLS
1. **Backend RBAC & Resource Checks (`backend/app/api/deps.py`):**
   - `require_admin` and `require_parent` enforce role boundaries.
   - `get_authorised_student` and `get_authorised_trip` verify `ParentStudentLink` and `StudentAssignment` ownership within `current_user.school_id`.
2. **Database Composite Foreign Keys:** Prevent cross-school assignments even at raw SQL level.
3. **PostgreSQL Row-Level Security (RLS):**
   - Enabled on `students`, `parent_student_links`, `student_assignments`, `trips`, `gps_records`, and `deletion_requests`.
   - Uses a restricted non-superuser, `NOBYPASSRLS` role (`ps10_app_runtime`).
   - Session context (`app.current_school_id`, `app.current_user_id`, `app.current_role`) is bound per transaction via `set_config(..., true)` (`SET LOCAL`), preventing pooled connection leakage across requests.

## 4. Audit Logging & Personal Data Deletion
- `access_logs` records `actor_user_id`, `action`, `resource_type`, `resource_id`, `request_id`, `outcome`, and timestamp without storing passwords, JWTs, or PII.
- Parents can submit `deletion_requests` (`POST /api/v1/parent/deletion-requests`) for admin review (`PATCH /api/v1/admin/deletion-requests/{id}`). Shared historical trip telemetry is preserved in anonymised form rather than auto-deleted.

## 5. Known Security Limitations (Day 2)
- Not production-ready: `COOKIE_SECURE=false` for localhost HTTP; TLS termination via Nginx is deferred to later stages.
- Transitive npm advisory (`postcss` inside `next@15.5.31`) and `starlette 0.46.2` (`fastapi==0.115.12` constraint) remain documented as pending major/minor framework upgrades.
