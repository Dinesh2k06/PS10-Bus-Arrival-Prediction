# Notification System & Transactional Outbox (Day 5)

## Transactional Outbox (`event_outbox` + `notifications`)
- `events` and `event_outbox` (`PENDING`) rows are inserted in the same PostgreSQL transaction.
- Celery Beat schedules `process_outbox_task` every 5 seconds; `celery-worker` claims pending rows with `SELECT ... FOR UPDATE SKIP LOCKED`.
- Authorised parent recipients are resolved from `ParentStudentLink` + active `StudentAssignment` for the trip's `schedule_id` (and `stop_id` for `DELAY`/`ARRIVAL`).
- `uq_notifications_event_recipient` (`(event_id, recipient_user_id)`) prevents duplicate notifications even under concurrent worker execution or retries.
- Transient delivery failures retry with delays of **5s, 15s, 30s**; after 3 attempts, the outbox row is marked `FAILED` with `last_error` visible in `/api/v1/admin/eta/overview`.

## Parent Notification Centre & SSE
- APIs: `GET /api/v1/parent/notifications`, `GET /api/v1/parent/notifications/unread-count`, `POST /api/v1/parent/notifications/{id}/read`, `POST /api/v1/parent/notifications/read-all`.
- PostgreSQL RLS (`notifications_parent_policy`) and explicit backend ownership checks prevent cross-parent access.
- SSE (`/api/v1/parent/trips/{trip_id}/stream`) delivers `snapshot`, `gps_update`, `freshness_update`, `eta_update` (filtered to the parent's assigned stops), `notification_update`, and `trip_status`.


## Stage E3.3 Lifecycle & Preparation Notifications
- Added `TRIP_STARTED`, `GET_READY` (`<= 10m`), `PROCEED_TO_STOP` (`<= 5m`), `BUS_NEARBY` (`<= 500m`), and `SCHOOL_ARRIVAL` (replacing redundant morning `COMPLETION`).
- Enforced `BUS_NEARBY > PROCEED_TO_STOP > GET_READY` priority with `PREPARATION_SUPPRESSED` markers and `GpsFreshness.LIVE` gating.
