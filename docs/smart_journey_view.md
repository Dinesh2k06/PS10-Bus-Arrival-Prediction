# Smart Journey View & Linear Tracking (E1)

- **API:** `GET /api/v1/parent/trips/{trip_id}/journey` and SSE `snapshot` / `journey_update` events on `/api/v1/parent/trips/{trip_id}/stream`.
- **UI Components:** `frontend/src/components/SmartJourneyView.tsx` and `ParentArrivalCard.tsx` share one authoritative `SmartJourneyResponse` state with `LiveMap`.
- **Synchronized Clock:** `ParentArrivalCard` renders synchronized `Asia/Kolkata` current time (`HH:MM:SS`) and countdown (`HH:MM:SS`) using `Date.now() + clockOffsetMs` (`server_time - clientNow`).
- **GPS Outage Behaviour:** When GPS becomes `STALE` or `UNAVAILABLE`, the linear bus marker freezes at its last verified `distance_travelled_m` with a `"Last known"` badge while eligible historical ETA fallback continues.


## E1.1 Updates
- `parent/page.tsx` always renders the Linear Journey View container when `Journey View` is selected (never silently falling back to the map while loading).
- `SmartJourneyView.tsx` renders distinct icons for `ORIGIN` (`🏁`), `PASSENGER_STOP` (`🚏`), `LANDMARK` (`📍`), and `DESTINATION` (`🏫`), a progress bar, distance markers, and an explicit `Last verified GPS` timestamp.
