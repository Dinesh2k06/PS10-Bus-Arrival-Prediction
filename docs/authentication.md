# Authentication Workflow (PS10 – Day 2)

## 1. Overview
- **Roles:** `ADMIN` and `PARENT` (the GPS simulator is a system component authenticated via `device_credentials`, not an application user role).
- **No Public Parent Registration:** Accounts are provisioned by school administrators or seeded for local development. Admin-created accounts use single-use, expiring activation tokens stored as SHA-256 hashes (`POST /api/v1/auth/activate`).
- **Token Storage:** JWT access tokens and opaque refresh tokens are stored exclusively in **HTTP-only cookies** (`ps10_access_token`, `ps10_refresh_token`), never in browser `localStorage` or `sessionStorage`.

## 2. Login, Refresh & Logout Flow

1. **Login (`POST /api/v1/auth/login`):**
   - Checks Redis-backed login rate limit (`5` failed attempts per `60s` window -> `429 Too Many Requests`).
   - Verifies password against Argon2id hash (`argon2-cffi`).
   - Returns generic `401 Invalid email or password` on failure without revealing account existence.
   - Creates a `user_sessions` row storing SHA-256 hashes of the refresh token and CSRF token.
   - Issues:
     - `ps10_access_token` (JWT, `HttpOnly`, `SameSite=lax`, `15 min` expiry, `iss`, `aud`, `sub`, `role`, `school_id`, `sid`)
     - `ps10_refresh_token` (opaque token, `HttpOnly`, scoped to `/api/v1/auth`, `7 days`)
     - `ps10_csrf_token` (readable by frontend JS to echo in `X-CSRF-Token` header)

2. **Refresh Rotation (`POST /api/v1/auth/refresh`):**
   - Requires `X-CSRF-Token` matching `ps10_csrf_token` and `user_sessions.csrf_token_hash`.
   - Validates `ps10_refresh_token` hash against `user_sessions` (must not be revoked or expired).
   - Rotates both refresh token and CSRF token in `user_sessions` so old refresh tokens cannot be reused.

3. **Logout (`POST /api/v1/auth/logout`):**
   - Requires `X-CSRF-Token`.
   - Marks `user_sessions.revoked_at = NOW()` and clears all auth cookies.
   - Subsequent requests with the revoked access token are rejected (`401`).
