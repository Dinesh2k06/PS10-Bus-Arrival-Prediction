# Student-Specific Parent Notifications

## Root Cause & Fix
Previously, `event_service.process_outbox_batch` resolved only `parent_user_id`s and emitted one generic message per parent, omitting which child was affected.

## Implemented Solution
- **Schema (`e7f8a9b0c1d2`)**: Added nullable `student_ids` (JSON), `student_names` (JSON), `bus_code`, `direction`, `stop_name`, `expected_arrival`, and `delay_minutes` columns to `notifications`.
- **Authorised Resolution (`_authorised_parent_students_for_event`)**: Resolves `(parent_user_id -> list[Student])` from active `StudentAssignment` and `ParentStudentLink` records scoped to the trip's `schedule_id` (and `stop_id` for stop-level events).
- **Deduplication Preserved**: Multiple children of the same parent sharing the same bus/stop are combined into **one** `Notification` row (`uq_notifications_event_recipient`) listing all associated children's names.
- **Cross-Parent Privacy**: Neither `notifications` rows nor Redis `notification_update` SSE payloads expose another parent's children.
- **Legacy Fallback**: Historical notifications with `student_ids = null` remain readable without fabricating student associations.
- **Parent UI (`ParentNotificationCentre.tsx`)**: Displays student badges, bus/direction, stop/expected arrival, and adds `All Children` / per-child and `All` / `Unread` filters in English and Tamil.
