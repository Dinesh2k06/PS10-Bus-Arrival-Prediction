# Route Lifecycle & Compatibility Audit (E1)

## Audit Scope
Inspected all five synthetic Coimbatore routes (`RT-01` through `RT-05`) and all ten schedules (`SCH-AM-01..05`, `SCH-PM-01..05`) in `backend/app/core/seed.py`.

## Route Summary
- **Morning (`SCH-AM-01..05`, `07:15 IST`):**
  - **Origin (Current Geometry):** `STP-0X-1` (Pickup Stop 1, `point_sequence = 0`).
  - **Passenger Stops:** `STP-0X-1` → `STP-0X-2` → `STP-0X-3` → `STP-0X-4` → `STP-0X-5` (`7:15, 7:22, 7:29, 7:36, 7:43 IST`).
  - **Destination:** `Coimbatore Synthetic Academy Campus` (`STP-SCHOOL`, `11.0168, 76.9558`, `point_sequence = 5`).
- **Evening (`SCH-PM-01..05`, `15:30 IST`):**
  - **Origin:** `Coimbatore Synthetic Academy Campus` (`STP-SCHOOL`, reversed geometry index `0`).
  - **Passenger Stops:** `STP-0X-5` → `STP-0X-4` → `STP-0X-3` → `STP-0X-2` → `STP-0X-1` (`15:37, 15:44, 15:51, 15:58, 16:05 IST`).
  - **Destination:** Corridor terminal `STP-0X-1`.

## Compatibility Findings & Decision
1. **Morning Origin vs. Bus Shed:** In the existing 6-point `RouteGeometry`, `point_sequence = 0` is Pickup Stop 1 (`STP-0X-1`), not a separate bus shed/depot, and `STP-SCHOOL` is present in `RouteGeometry` (`point_sequence = 5`) but omitted from `ScheduleStop`.
2. **ML & Historical Data Preservation:** Adding a new depot waypoint before `STP-0X-1` would shift `segment_idx` and `cumulative_distances_m` across all 500 historical trips (`394,362` ML rows) and invalidate `v1.0.0-day4` LightGBM (`MAE = 5.5977 min`). Therefore, `RouteGeometry`, `RouteStop`, and ML encodings were **preserved unchanged**.
3. **Evening Stop-Distance Fix:** Fixed `eta_service.py` and `journey_service.py` to match each `TripStop` to its coordinate in directional `RouteGeometry` rather than assuming `stop_sequence - 1`, ensuring accurate evening remaining distances without altering geometry.


## E1.1 Correction: Morning Depot & V2 Route Geometry
- Added `STP-DEPOT` (`Coimbatore Central Bus Depot (Synthetic Origin)`, `11.0285, 76.9515`) as the explicit morning origin (`point_sequence = 0`) for all five routes, followed by `Stop 1..5` (`7:15..7:43 IST`) and `STP-SCHOOL` (`7:50 IST`, `seq 6` in `ScheduleStop`).
- Evening routes preserve `School -> Stop 5..1` (`15:30..16:05 IST`) via `get_directional_geometry_points()`, excluding the morning depot.
- Preserved V1 (`artifacts/models_v1/`, `reports/ml_v1/`, `v1.0.0-day4`: Baseline `10.1341 min`, LightGBM `5.5977 min`, `44.76%` improvement) and trained V2 (`artifacts/models_v2/`, `reports/ml_v2/`, `v2.0.0-e1.1`: Baseline `15.8406 min`, LightGBM `8.1930 min`, `48.28%` improvement).
