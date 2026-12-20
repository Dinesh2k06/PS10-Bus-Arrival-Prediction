# Event Processing & Deduplication (Day 5)

## Logical Events (`events` table)
Every logical event enforces database-level uniqueness via `uq_events_logical_id`:
- **Delay:** `{trip_id}-{stop_id}-DELAY` — created only when `predicted_arrival - scheduled_arrival > 300` seconds (strictly greater than 5 minutes). Repeated ETA updates never create duplicate delay events.
- **Verified Arrival:** `{trip_id}-{stop_id}-ARRIVAL` — created only when **fresh (`LIVE`) accepted GPS** shows **two consecutive qualifying observations** within `50m` (Haversine) of the next expected `TripStop` at `<= 5 km/h`. Stale GPS, countdown=0, and hidden simulator state cannot confirm arrival.
- **Trip Completion:** `{trip_id}-COMPLETION` — created automatically when the final destination stop arrival is verified, transitioning the trip to `COMPLETED` and invalidating `gps:latest:{trip_id}` and `eta:latest:{trip_id}` Redis caches. Admin cancellation (`CANCELLED`) is recorded separately and never treated as destination arrival.
