# Intelligent Live Map Design (`E3.4.1`)

## Overview
Both the Parent Live Map (`frontend/src/components/LiveBusMap.tsx`) and Admin Fleet Map (`frontend/src/components/AdminFleetMap.tsx`) use Leaflet + OpenStreetMap with shared original SVG `DivIcon` builders (`frontend/src/lib/map-icons.ts`).

## SVG Bus Marker States
- **LIVE** (`#2563EB` blue, pulsing halo): Active trip with fresh GPS and speed > 2 km/h.
- **STOPPED** (`#475569` slate): Fresh GPS with speed <= 2 km/h or inactive trip.
- **DELAYED** (`#D97706` amber, pulsing halo): Fresh GPS and delay > 5 minutes.
- **STALE** (`#64748B` slate, amber border + `!` badge): Stale or extended GPS outage; position remains frozen at last verified coordinates.
- **UNAVAILABLE** (`#64748B` slate, red border + `×` badge): GPS unavailable.
- When `isDelayed` coexists with `STALE` or `UNAVAILABLE`, GPS freshness remains the primary badge and a separate `DELAY` indicator is shown.

## Route & Stop Markers (`LiveBusMap.tsx`)
- **Origin**: Central Bus Depot (`DEPOT` garage icon) for morning trips; School (`SCHOOL` icon) for evening trips.
- **Destination**: School (`SCHOOL` icon) for morning trips; final drop-off stop for evening trips.
- **Passenger Stops**: Highlighted star badge for the parent's assigned stop, green check for `ARRIVED_CONFIRMED`, amber warning for `PASSED_UNCONFIRMED`, and blue/slate for `APPROACHING`/`UPCOMING`.
- **Landmarks**: Compact flag icon positioned along the route polyline via `distance_along_route_m` interpolation.
- **Polylines (`frontend/src/lib/route-progress.ts`)**: Route geometry is orthogonally projected onto each ordered segment (`[Depot, Stop1..5, School]` for morning, `[School, Drop-offs]` for evening) at the bus's animated verified GPS position with monotonic progress tracking (`maxProgressMRef`) and out-of-order observation filtering (`lastObsMsRef`). Travelled portion renders in dashed grey (`#94A3B8`); untravelled portion renders in solid blue (`#2563EB`). When GPS is stale/disconnected, both marker and split boundary freeze at the last verified position; completed trips render 100% travelled.

## Controls & Dark Mode
- Map info bar (`bus_code`, `route_name`, GPS freshness, remaining distance, `Simulated Route` badge), collapsible Legend, `Recenter on Bus`, `Fit Route` / `Fit Fleet`, and `Expand / Collapse` height toggle.
- Dark-mode CSS rules in `globals.css` style `.leaflet-popup-content-wrapper`, `.leaflet-popup-tip`, `.leaflet-control-zoom a`, and `.leaflet-control-attribution` without inverting map tiles.
