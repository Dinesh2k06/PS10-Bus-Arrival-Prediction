# GPS Simulation Engine & Controls (PS10 – Day 3)

## 1. Architecture & Decoupled Stepping
- **Engine (`backend/app/simulator/engine.py`):** `GpsSimulationEngine` is wall-clock-independent (`advance_bus(bus_id, dt_seconds)`), enabling both live 10-second ticks and accelerated offline historical simulation in Day 4.
- **Background Runner (`backend/app/simulator/runner.py`):** Runs a 10-second `asyncio` loop inside FastAPI `lifespan`, guarded by a Redis distributed leader lock (`sim:leader_lock`, `EX 25`) so restarts or multiple workers never run duplicate simulator loops.
- **Recovery:** On startup/tick, `SimulatorRunner._sync_active_trips()` reloads any `ACTIVE` trips from PostgreSQL into `sim_engine`.

## 2. Movement, Traffic & Direction
- **Route Geometry Interpolation:** Buses move along ordered `route_geometry` coordinates using Haversine distance (`geo.haversine_km`) and linear interpolation (`geo.interpolate_point`).
- **Morning vs. Evening:** Morning (`MORNING`) trips traverse `route_geometry` forward; Evening (`EVENING`) trips reverse `route_geometry` and stop sequence.
- **Traffic Conditions (Synthetic):**
  - `NORMAL`: `25–45 km/h`
  - `MODERATE`: `15–30 km/h`
  - `HEAVY`: `5–15 km/h`
- **Stop Dwell:** Reaching an intermediate stop triggers `dwell_remaining_sec = 20s` at `0 km/h`.

## 3. Pause vs. GPS Disconnect
- **Pause Movement:** `speed_kmh = 0`, position stays fixed; GPS continues reporting stationary coordinates.
- **Disconnect GPS:** Bus continues moving internally; observations are appended to `buffered_observations` without calling ingestion. The parent map marker remains frozen at the last verified coordinate.
- **Reconnect GPS:** `reconnect_and_flush()` replays buffered observations chronologically into `POST /api/v1/gps/ingest` logic, preserving history without overwriting newer verified positions.
