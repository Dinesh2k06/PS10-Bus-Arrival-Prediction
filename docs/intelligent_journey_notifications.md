# Intelligent Journey Lifecycle Notifications (`E3.3`)

## Event Types & Logical Event IDs
- `TRIP_STARTED` (`{trip_id}-START`): Emitted once when a trip transitions to `ACTIVE`. Distinguishes trip activation from verified physical movement.
- `GET_READY` (`{trip_id}-{stop_id}-GET_READY`): Remaining ETA `<= 10` minutes (`NOTIFICATION_GET_READY_MINUTES`).
- `PROCEED_TO_STOP` (`{trip_id}-{stop_id}-PROCEED_TO_STOP`): Remaining ETA `<= 5` minutes (`NOTIFICATION_PROCEED_TO_STOP_MINUTES`).
- `BUS_NEARBY` (`{trip_id}-{stop_id}-BUS_NEARBY`): Remaining forward directional route distance `<= 500` metres (`NOTIFICATION_BUS_NEARBY_METRES`).
- `DELAY` (`{trip_id}-{stop_id}-DELAY`): Predicted lateness strictly `> 300` seconds.
- `ARRIVAL` (`{trip_id}-{stop_id}-ARRIVAL`): Verified 2-observation stop arrival.
- `STOP_PASSED_UNCONFIRMED` (`{trip_id}-{stop_id}-PASSED_UNCONFIRMED`): Stop crossed without arrival confirmation.
- `SCHOOL_ARRIVAL` (`{trip_id}-SCHOOL_ARRIVAL`): Verified morning arrival at school (suppresses redundant `COMPLETION` notification).
- `COMPLETION` (`{trip_id}-COMPLETION`): Evening route completion at final scheduled stop.

## Priority, Fluctuation & Outage Protection
- **Priority**: `BUS_NEARBY > PROCEED_TO_STOP > GET_READY`. When multiple thresholds are crossed together, only the highest-priority stage is queued to `event_outbox`; lower stages are persisted as `PREPARATION_SUPPRESSED` without outbox delivery.
- **ETA Fluctuation Protection**: `uq_events_logical_id` ensures each stage triggers at most once per `(trip_id, stop_id)` even if ETAs oscillate (`11m -> 9m -> 12m -> 8m`).
- **GPS Outage Protection**: Preparation alerts require `GpsFreshness.LIVE`, `eta_eligible=True`, and `lifecycle_status in ("UPCOMING", "APPROACHING")`. They are never emitted from `STALE`/`EXTENDED_OUTAGE`/`UNAVAILABLE` GPS, buffered historical replays, or `PASSED_UNCONFIRMED`/`ARRIVED_CONFIRMED` stops.
