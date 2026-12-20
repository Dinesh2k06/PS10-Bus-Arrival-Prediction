# Fleet Monitoring & All-Bus Live Map

## Database-Derived KPIs (`GET /api/v1/admin/fleet/overview`)
All fleet KPIs are computed directly from PostgreSQL, Redis latest-GPS cache, and cached stop ETAs:
- **Total Buses**: Active and inactive buses scoped to `school_id`.
- **Active Trips / Inactive Buses**: Buses with an `ACTIVE` trip vs buses without an active trip.
- **Delayed Buses**: Deduplicated count of active buses having at least one upcoming stop with `delay_flag=True` or `delay_minutes > 5.0` (a bus with multiple delayed stops is counted once).
- **Live / Stale / Unavailable GPS Buses**: Classified using `GpsFreshness` (`LIVE`, `STALE`/`EXTENDED_OUTAGE`, `UNAVAILABLE`).
- **Completed Trips**: Historical count of `TripStatus.COMPLETED` trips.

## All-Bus Live Map (`AdminFleetMap.tsx`)
- Powered by Leaflet and OpenStreetMap with attribution preserved.
- Supports filtering by trip/delay status and route code, selecting a bus, **Fit Fleet**, and **Recenter Selected**.
- Stale/disconnected bus markers remain frozen at their last verified GPS coordinates and are never extrapolated.
- Displays a graceful warning banner on map tile failure while keeping the fleet table and `SmartJourneyView` operational.

## Bus Detail View (`GET /api/v1/admin/buses/{bus_id}/detail`)
Reuses `build_smart_journey(..., assigned_stop_id=None)` and `SmartJourneyView` so administrators inspect the exact same route projection, landmarks, and stop ETAs as parents.
