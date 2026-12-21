# Stop Lifecycle State Machine (`E3.2`)

## Persistent States (`trip_stops.lifecycle_status`)
- **`UPCOMING`**: Initial state for unreached stops.
- **`APPROACHING`**: Bus is within `500m` forward along the directional route.
- **`ARRIVED_CONFIRMED`**: Verified by 2 consecutive `ACCEPTED` GPS observations within `50m` and `<= 5.0 km/h`. Terminal state; sets `actual_arrival_at` and disables future ETA inference (`eta_eligible = false`).
- **`PASSED_UNCONFIRMED`**: Sustained verified route progress is past the stop (`> +150m`) without arrival confirmation. Disables future ETA inference (`eta_eligible = false`, `predicted_arrival = null`, `delay_flag = null`). Cannot regress to `UPCOMING`, but can be upgraded to `ARRIVED_CONFIRMED` if valid historical GPS evidence arrives later.

## Separation from GPS Freshness
GPS freshness (`LIVE`, `STALE`, `EXTENDED_OUTAGE`, `UNAVAILABLE`) remains independent from `lifecycle_status`. Stale GPS alone never marks a stop as passed.
