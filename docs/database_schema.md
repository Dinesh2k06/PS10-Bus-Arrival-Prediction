# Database Schema Design (PS10 – Parent Bus Arrival & Delay Prediction Portal)

## 1. Implementation Scope (Day 2 vs. Deferred)

- **Implemented in Day 4 (21 tables total):**
  - Day 2–3 tables (19): `schools`, `users`, `students`, `parent_student_links`, `device_credentials`, `buses`, `routes`, `stops`, `route_stops`, `route_geometry`, `schedules`, `schedule_stops`, `student_assignments`, `trips`, `trip_stops`, `gps_records`, `user_sessions`, `access_logs`, `deletion_requests`
  - Day 4 tables (2): `segment_statistics`, `model_versions`
- **Deferred to Day 5 / Later Stages (4 tables):**
  - Group 4: `eta_predictions`, `events`, `notifications`, `event_outbox`

---

## 2. Entity-Relationship Diagram

```mermaid
erDiagram
    schools ||--o{ users : "owns"
    schools ||--o{ students : "enrolls"
    schools ||--o{ buses : "operates"
    schools ||--o{ routes : "defines"
    schools ||--o{ stops : "maintains"
    schools ||--o{ trips : "scopes"
    schools ||--o{ access_logs : "audits"

    users ||--o{ parent_student_links : "parent"
    students ||--o{ parent_student_links : "child"
    users ||--o{ user_sessions : "authenticates"
    users ||--o{ deletion_requests : "requests"

    buses ||--o{ device_credentials : "authenticates"
    buses ||--o{ schedules : "assigned"
    buses ||--o{ trips : "runs"

    routes ||--o{ route_stops : "orders"
    stops ||--o{ route_stops : "included_in"
    routes ||--o{ route_geometry : "waypoints"
    routes ||--o{ schedules : "scheduled_on"

    schedules ||--o{ schedule_stops : "timetables"
    stops ||--o{ schedule_stops : "scheduled_at"
    schedules ||--o{ trips : "instantiates"

    students ||--o{ student_assignments : "assigned_to"
    schedules ||--o{ student_assignments : "carries"
    stops ||--o{ student_assignments : "boards_at"

    trips ||--o{ trip_stops : "snapshots"
    stops ||--o{ trip_stops : "stop_ref"
```

---

## 3. Primary Key, Timestamp, and Ownership Conventions

- **Primary Keys:** UUIDv4 (`UUID(as_uuid=True)`) for all entities, generated in Python/PostgreSQL to avoid enumerable sequential IDs on API endpoints.
- **Timestamps:** Timezone-aware UTC (`TIMESTAMP WITH TIME ZONE` / `DateTime(timezone=True)`).
- **School-Level Data Ownership:** Every core domain table carries `school_id` (or derives it from a school-scoped parent FK) so cross-school queries and assignments are prevented at both application and database levels.

---

## 4. Logical Table Specifications

### Group 1: Identity and Access (Implemented)

| Table | Purpose | PK & FKs | Key Columns, Constraints & Indexes |
| :--- | :--- | :--- | :--- |
| `schools` | Multi-tenant school boundary | PK `id` | `code` (unique), `name`, `latitude`, `longitude`, `timezone`, `is_active` |
| `users` | Admin & Parent accounts | PK `id`; FK `school_id` | `email` (unique), `password_hash` (Argon2id), `role` (`ADMIN`/`PARENT`), `full_name`, `is_active`, `activation_token_hash`, `activation_expires_at` |
| `students` | Synthetic student records | PK `id`; FK `school_id` | `student_code`, `display_name`, `grade_label`, `is_active`; Unique `(school_id, student_code)` |
| `parent_student_links` | Many-to-many parent–child authorisation | PK `id`; FK `school_id`, `parent_user_id`, `student_id` | `relationship_type`; Unique `(parent_user_id, student_id)`; Index `(school_id, parent_user_id)` |
| `device_credentials` | Bus-scoped simulator credentials (Day 3 prep) | PK `id`; FK `school_id`, `bus_id` | `key_prefix`, `secret_hash`, `is_revoked`, `last_used_at`; Unique `key_prefix` |

### Group 2: Transportation (Implemented)

| Table | Purpose | PK & FKs | Key Columns, Constraints & Indexes |
| :--- | :--- | :--- | :--- |
| `buses` | Simulated school buses | PK `id`; FK `school_id` | `bus_code`, `registration_no`, `capacity`, `is_active`; Unique `(school_id, bus_code)` |
| `routes` | Named bus routes & direction | PK `id`; FK `school_id` | `route_code`, `name`, `direction` (`MORNING_PICKUP`/`EVENING_DROPOFF`), `is_active`; Unique `(school_id, route_code)` |
| `stops` | Pickup/drop-off locations | PK `id`; FK `school_id` | `stop_code`, `name`, `latitude`, `longitude`, `is_school_stop`; Unique `(school_id, stop_code)` |
| `route_stops` | Ordered stops on a route | PK `id`; FK `route_id`, `stop_id` | `stop_sequence` (`> 0`), `distance_from_start_km`; Unique `(route_id, stop_sequence)`, `(route_id, stop_id)` |
| `route_geometry` | Ordered synthetic route waypoints | PK `id`; FK `route_id` | `point_sequence` (`>= 0`), `latitude`, `longitude`; Unique `(route_id, point_sequence)` |
| `schedules` | Bus + Route + Shift timetable | PK `id`; FK `school_id`, `bus_id`, `route_id` | `schedule_code`, `shift` (`MORNING`/`EVENING`), `departure_time`, `is_active`; Unique `(school_id, schedule_code)` |
| `schedule_stops` | Planned arrival time per stop | PK `id`; FK `schedule_id`, `stop_id` | `stop_sequence`, `planned_arrival_time`; Unique `(schedule_id, stop_sequence)`, `(schedule_id, stop_id)` |
| `student_assignments` | Student assigned to schedule & stop | PK `id`; FK `school_id`, `student_id`, `schedule_id`, `stop_id` | `is_active`; Unique `(student_id, schedule_id)` |

### Group 3: Trips and GPS

| Table | Status | Purpose | PK, FKs & Constraints |
| :--- | :--- | :--- | :--- |
| `trips` | **Implemented (Day 2)** | Actual bus run instance | PK `id`; FK `school_id`, `bus_id`, `schedule_id`; `service_date`, `status` (`SCHEDULED`/`ACTIVE`/`COMPLETED`/`CANCELLED`). **Partial Unique Index** on `(bus_id)` where `status = 'ACTIVE'` prevents multiple active trips per bus. |
| `trip_stops` | **Implemented (Day 2)** | Scheduled arrival snapshot per trip | PK `id`; FK `trip_id`, `stop_id`; `stop_sequence`, `scheduled_arrival_at`, `actual_arrival_at`; Unique `(trip_id, stop_sequence)` |
| `gps_records` | *Deferred (Day 3)* | Raw 10s telemetry points | PK `id`; FK `trip_id`, `bus_id`; `recorded_at`, `latitude`, `longitude`, `speed_kmh` |
| `segment_statistics` | *Deferred (Day 3)* | Historical segment speeds for fallback ETA | PK `id`; FK `route_id`, `from_stop_id`, `to_stop_id`; `avg_speed_kmh`, `sample_count` |

### Group 4: AI and Notifications (*All Deferred to Days 3–4*)

| Table | Status | Purpose |
| :--- | :--- | :--- |
| `model_versions` | *Deferred* | Tracks offline-trained LightGBM `.joblib` artifacts, metrics, and active flag |
| `eta_predictions` | *Deferred* | Stores ML / historical-fallback stop ETA predictions per GPS update |
| `events` | *Deferred* | Deduplicated trip events (`DELAY_GT_5M`, `ARRIVED_STOP`, `TRIP_COMPLETED`) |
| `notifications` | *Deferred* | Parent notification delivery records linked to `events` |
| `event_outbox` | *Deferred* | Transactional outbox for reliable async Celery notification dispatch |

### Group 5: Privacy and Audit (Implemented)

| Table | Purpose | PK, FKs & Retention Policy |
| :--- | :--- | :--- |
| `user_sessions` | Server-side refresh/session tracking & revocation | PK `id`; FK `user_id`; `refresh_token_hash` (unique), `csrf_token_hash`, `expires_at`, `revoked_at`. Retention: purge 30 days after expiry/revocation. |
| `access_logs` | Security & resource-access audit trail | PK `id`; FK `school_id`, `actor_user_id` (nullable); `action`, `resource_type`, `resource_id`, `request_id`, `outcome`, `created_at`. Retention: 180 days (anonymised actor on deletion). |
| `deletion_requests` | Parent personal-data deletion requests & admin review | PK `id`; FK `school_id`, `parent_user_id`, `reviewed_by_user_id`; `status` (`PENDING`/`APPROVED`/`REJECTED`/`COMPLETED`), `reason`, `review_notes`. Shared historical trip telemetry is never auto-deleted. |


## Stage E3 Migration (`e7f8a9b0c1d2`)
- Extended `notifications` table (26-table schema preserved) with nullable columns: `student_ids` (JSON), `student_names` (JSON), `bus_code` (VARCHAR(32)), `direction` (VARCHAR(16)), `stop_name` (VARCHAR(120)), `expected_arrival` (TIMESTAMPTZ), and `delay_minutes` (FLOAT).


## Stage E3.1 Migration (`f1a2b3c4d5e6`)
- Added `schedule_calibration_audits` table (`school_id`, `schedule_id`, `applied_by_user_id`, `previous_departure_time`, `new_departure_time`, `previous_stops_snapshot`, `new_stops_snapshot`, `calibration_params`) for rollback and auditability.


## Stage E3.2 Migration (`a1b2c3d4e5f7`)
- Extended `trip_stops` with `lifecycle_status` (`VARCHAR(24)`, default `'UPCOMING'`), `passed_at` (`TIMESTAMPTZ`), and `reconciled_from_gps_outage` (`BOOLEAN`, default `false`), backfilling `'ARRIVED_CONFIRMED'` for rows with `actual_arrival_at IS NOT NULL`.
