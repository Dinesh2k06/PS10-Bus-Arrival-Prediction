# Deterministic Journey Assistant (E1)

- Implemented in `backend/app/services/assistant_service.py` without external LLM APIs.
- **Supported States:** `NOT_STARTED`, `DEPARTED`, `MOVING_NORMALLY`, `MOVING_SLOWLY`, `TEMPORARILY_STOPPED`, `WAITING_AT_STOP`, `APPROACHING_ASSIGNED_STOP`, `ASSIGNED_STOP_ARRIVED`, `TRIP_COMPLETED`, `TRIP_CANCELLED`.
- **Conservative Rules:**
  - Never claims traffic congestion, breakdowns, or child boarding.
  - When `gps_freshness != LIVE`, never describes current movement as a verified fact.
  - Maintains independent `is_delayed`, `gps_freshness`, and `prediction_available` flags.
- **Quick Questions (`GET /api/v1/parent/trips/{trip_id}/assistant/ask`):** `WHERE_IS_MY_BUS`, `WHEN_WILL_IT_ARRIVE`, `WHY_IS_IT_LATE`, `WHEN_SHOULD_I_GET_READY`, `WHY_IS_LOCATION_NOT_UPDATING`, `HAS_BUS_ARRIVED`, `WHAT_IS_NEXT_STOP` with `message_key` and `tamil_message_key` (`ta.*`) prepared for E2.
