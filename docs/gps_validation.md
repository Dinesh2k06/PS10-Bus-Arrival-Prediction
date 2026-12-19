# GPS Ingestion & Validation Rules (PS10 – Day 3)

## 1. Ingestion Endpoint & Device Auth
- **Endpoint:** `POST /api/v1/gps/ingest`
- **Authentication:** Bus-scoped `DeviceCredential` headers (`X-Device-Key` + `X-Device-Secret`, verified via SHA-256 `hash_token` and `hmac.compare_digest`).
- **Scope Validation:** Credential must not be revoked, `device.bus_id == payload.bus_id`, `bus.school_id == device.school_id`, `trip.bus_id == payload.bus_id`, and `trip.status == ACTIVE`.

## 2. Configurable Validation Thresholds
| Threshold | Default | Purpose |
| :--- | :--- | :--- |
| `GPS_MAX_SPEED_KMH` | `110.0 km/h` | Rejects/quarantines implausible reported speeds |
| `GPS_MAX_JUMP_SPEED_KMH` | `140.0 km/h` | Quarantines implausible geographic jumps (> 0.1 km) |
| `GPS_FUTURE_TOLERANCE_SECONDS` | `30 s` | Quarantines observations too far in the future |

## 3. Late, Duplicate & Conflicting Handling
- **Chronological Neighbor Check:** Late observations are compared against `prev_rec` (`recorded_at <= incoming`) and `next_rec` (`recorded_at > incoming`) in `gps_records`, so valid delayed points are accepted into history.
- **Duplicate Sequence (`(trip_id, sequence_number)`):**
  - Identical payload → `200 OK` with `status: "DUPLICATE_IGNORED"`.
  - Different payload → `409 Conflict`.
- **Quarantine Isolation:** `QUARANTINED` records are persisted to `gps_records` with `rejection_reason` for auditability, but never update Redis or parent SSE streams.
