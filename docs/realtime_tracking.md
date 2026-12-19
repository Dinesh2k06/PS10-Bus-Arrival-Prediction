# Real-Time Tracking, Redis Cache & SSE (PS10 – Day 3)

## 1. Redis Latest Verified Location Cache
- **Key:** `trip:latest_gps:{trip_id}` (TTL `3600s`, invalidated when trip completes or is cancelled).
- **Atomic Ordering:** Updated via a Redis Lua script comparing `(recorded_at_ms, sequence_number)` so late or out-of-order observations can never overwrite a newer verified location.
- **PostgreSQL Fallback:** `get_latest_gps_with_fallback()` reconstructs the latest `ACCEPTED` `GpsRecord` from PostgreSQL on cache miss or Redis outage.

## 2. GPS Freshness Classifications
Calculated from the last valid `recorded_at` observation timestamp:
- `LIVE`: age `<= 30s`
- `STALE`: `30s < age <= 120s`
- `EXTENDED_OUTAGE`: `120s < age <= 600s`
- `UNAVAILABLE`: `age > 600s` or no accepted GPS observation

## 3. Authenticated Server-Sent Events (SSE)
- **Endpoint:** `GET /api/v1/parent/trips/{trip_id}/stream`
- **Security:** Validates parent session cookie, child link, active student assignment, and active trip on connect and revalidates every `5s` during long-lived streams (terminates immediately on session revocation, access loss, or trip completion).
- **Events:** `snapshot`, `gps_update`, `freshness_update` (emitted periodically even during GPS outages), `trip_status`, `heartbeat` (`15s`), and `stream_closed`.
- **Parent Map (`LiveBusMap.tsx`):** Loaded client-side via `next/dynamic(..., { ssr: false })` using Leaflet + React Leaflet + OpenStreetMap tiles with attribution and textual fallback if tiles fail.
