# Predefined Demonstration Scenarios (`POST /api/v1/admin/simulator/scenarios/{scenario_name}`)

All scenarios execute in `DEMONSTRATION` mode through the standard `create_trip_from_schedule`, `sim_engine.step_bus_and_ingest`, and `ingest_gps_observation` pathways. No ETAs, arrival events, or notifications are fabricated.

## Available Scenarios
1. `normal_journey`: Starts a morning demonstration trip and advances 6 GPS ticks under normal traffic.
2. `heavy_traffic`: Starts a morning demonstration trip at `10.0 km/h` (`HEAVY` traffic) and advances 6 GPS ticks.
3. `gps_failure`: Advances 3 live ticks, disconnects GPS, and advances 6 ticks while buffering observations and freezing the parent-visible location.
4. `gps_recovery`: Reconnects a disconnected GPS feed and flushes buffered observations via `reconnect_and_flush`.
5. `approaching_stop`: Advances 18 GPS ticks along the route towards Pickup Stop 1.
6. `journey_completion`: Simulates a full demonstration trip through verified destination arrival and automatic completion.
7. `multi_bus`: Starts and advances demonstration trips across up to 3 buses concurrently.

## Safety Confirmation
If a target bus already has an `ACTIVE` trip and `confirm_override=false`, the endpoint returns `409 Conflict` so the UI prompts the administrator for explicit confirmation before cancelling the active trip.
