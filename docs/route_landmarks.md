# Route Landmarks (E1)

## Schema Extension (25 → 26 Tables)
Added `route_landmarks` (`d6e7f8a9b0c1_add_route_landmarks.py`) with `id`, `school_id`, `route_id`, `direction` (`BOTH`/`MORNING`/`EVENING`), `name`, `landmark_type`, `latitude`, `longitude`, `distance_along_route_m`, `display_order`, and `is_active`.

## Separation from Passenger Stops & ML
- Two clearly labelled `(Synthetic Landmark)` entries per route (`JUNCTION`, `BUS_STAND`) are seeded in `backend/app/core/seed.py` and projected onto existing `RouteGeometry` using `project_gps_onto_route()`.
- Landmarks do **not** require bus dwell, do **not** change `RouteStop` ordering, do **not** generate arrival notifications, and are **excluded** from ML training and `EtaPrediction` targets.
