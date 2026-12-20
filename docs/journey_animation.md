# Smart Journey View & Live Map Animation (E2)

## Linear Journey Marker (`SmartJourneyView.tsx`)
- Uses native `requestAnimationFrame` with cubic ease-out (`850ms` duration) to interpolate `renderedDistM` between consecutive **verified** `distance_along_route_m` values.
- Vertical pixel position (`busTopPx`) is computed from measured `<li>` element bounding boxes and updated via `ResizeObserver` so resizing or compact/detailed toggling never misplaces the marker.
- **Safety & Reduced Motion:**
  - Respects `prefers-reduced-motion: reduce` (snaps immediately).
  - Never extrapolates past the latest verified GPS observation.
  - Freezes immediately when `gps_freshness !== "LIVE"` and displays `"Last known"`.
  - Snaps without long-distance animation on trip switch or reconnect jumps `> 3,000 m`.

## Live Map (`LiveBusMap.tsx`)
- Preserves Leaflet + OpenStreetMap attribution, adds **Recenter on Bus** and **Fit Route** controls, origin/destination/assigned-stop markers, tile-failure banner, and `800ms` verified-coordinate interpolation.
