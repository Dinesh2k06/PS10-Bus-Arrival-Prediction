# Intelligent Journey Engine (E1)

- Implemented in `backend/app/services/journey_service.py` (`build_smart_journey`) and `backend/app/schemas/journey.py` (`SmartJourneyResponse`).
- Projects the latest **accepted** GPS observation onto directional `RouteGeometry` (`MORNING` or reversed `EVENING`), enforcing backward-jump continuity (`BACKWARD_JUMP_TOLERANCE_M = 300m`).
- Computes `progress_percent`, `distance_travelled_m`, `remaining_distance_m` to the parent's assigned stop, `stops_before_assigned_stop`, `last_verified_stop`, `next_stop`, `last_passed_landmark`, `next_landmark`, and `prediction_revision` (`{obs_ts}|{freshness}|{trip_status}`).
- Passenger stop `ARRIVED` status is driven strictly by `TripStop.actual_arrival_at` (verified 50m geofence + `<= 5 km/h` + 2 consecutive `LIVE` GPS observations), never by projected distance alone.
