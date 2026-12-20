from datetime import date, datetime, timedelta, timezone

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models import (
    GpsRecord,
    GpsValidationStatus,
    RouteLandmark,
    Schedule,
    Stop,
    Trip,
    TripStatus,
    TripStop,
)
from app.schemas.journey import JourneyPointOut, JourneySummaryOut
from app.services.assistant_service import answer_quick_question, build_journey_assistant
from app.services.eta_service import invalidate_eta_cache
from app.services.journey_service import build_smart_journey
from app.services.trip_service import create_trip_from_schedule, transition_trip_status


def _login(client: TestClient, email: str, password: str) -> None:
    res = client.post(
        "/api/v1/auth/login", json={"email": email, "password": password}
    )
    assert res.status_code == 200


def test_journey_progress_landmarks_evening_and_noise_continuity(
    db_session: Session,
) -> None:
    sched_pm = db_session.scalar(
        select(Schedule).where(Schedule.schedule_code == "SCH-PM-01")
    )
    assert sched_pm is not None

    db_session.query(GpsRecord).delete()
    db_session.query(Trip).delete()
    db_session.commit()

    trip = create_trip_from_schedule(
        db_session,
        school_id=sched_pm.school_id,
        schedule_id=sched_pm.id,
        service_date=date(2026, 12, 20),
        actor_user_id=None,
        request_id="test-e1-pm",
        auto_start=True,
        simulation_mode="DEMONSTRATION",
    )
    invalidate_eta_cache(trip.id)

    trip_stops = db_session.scalars(
        select(TripStop)
        .where(TripStop.trip_id == trip.id)
        .order_by(TripStop.stop_sequence.asc())
    ).all()
    last_stop = db_session.scalar(
        select(Stop).where(Stop.id == trip_stops[-1].stop_id)
    )
    mid_stop = db_session.scalar(
        select(Stop).where(Stop.id == trip_stops[2].stop_id)
    )
    assert last_stop is not None and mid_stop is not None

    # Verify landmarks exist for RT-01 and are independent of TripStop
    lms = db_session.scalars(
        select(RouteLandmark).where(RouteLandmark.route_id == sched_pm.route_id)
    ).all()
    assert len(lms) >= 2

    now = datetime.now(timezone.utc)
    # First observation near mid_stop, then a noisy backward jump near origin
    r1 = GpsRecord(
        school_id=trip.school_id,
        bus_id=trip.bus_id,
        trip_id=trip.id,
        sequence_number=1,
        latitude=mid_stop.latitude,
        longitude=mid_stop.longitude,
        speed_kmh=30.0,
        recorded_at=now - timedelta(seconds=15),
        received_at=now - timedelta(seconds=15),
        validation_status=GpsValidationStatus.ACCEPTED,
    )
    r2 = GpsRecord(
        school_id=trip.school_id,
        bus_id=trip.bus_id,
        trip_id=trip.id,
        sequence_number=2,
        latitude=11.0168,  # School origin (backward jump > 300m)
        longitude=76.9558,
        speed_kmh=28.0,
        recorded_at=now - timedelta(seconds=5),
        received_at=now - timedelta(seconds=5),
        validation_status=GpsValidationStatus.ACCEPTED,
    )
    db_session.add_all([r1, r2])
    db_session.commit()

    resp = build_smart_journey(
        db_session, trip=trip, assigned_stop_id=last_stop.id, now=now
    )
    assert resp.journey.journey_type == "EVENING_DROPOFF"
    assert resp.journey.origin == "Coimbatore Synthetic Academy Campus"
    assert resp.route_points[0].point_type == "ORIGIN"
    assert resp.route_points[-1].point_type == "DESTINATION"
    assert any(p.point_type == "LANDMARK" for p in resp.route_points)
    # Continuity clamped backward jump to mid_stop progress (> 0m)
    assert resp.journey.distance_travelled_m > 1000.0
    assert resp.journey.remaining_distance_m is not None
    assert resp.journey.stops_before_assigned_stop == len(trip_stops) - 1

    # Stale GPS (> 30s) reports stale assistant message without movement claim
    stale_resp = build_smart_journey(
        db_session,
        trip=trip,
        assigned_stop_id=last_stop.id,
        now=now + timedelta(seconds=45),
    )
    assert stale_resp.journey.gps_freshness == "STALE"
    assert "delayed" in stale_resp.assistant.assistant_message.lower()

    transition_trip_status(
        db_session,
        trip=trip,
        new_status=TripStatus.CANCELLED,
        actor_user_id=None,
        request_id="cleanup-e1-pm",
    )


def test_deterministic_assistant_states_and_quick_questions() -> None:
    now = datetime.now(timezone.utc)
    stop_id = "00000000-0000-0000-0000-000000000001"
    base_journey = JourneySummaryOut(
        trip_id="00000000-0000-0000-0000-000000000010",
        bus_id="00000000-0000-0000-0000-000000000020",
        bus_code="BUS-01",
        route_code="RT-01",
        route_name="North Corridor",
        journey_type="MORNING_PICKUP",
        simulation_mode="DEMONSTRATION",
        trip_status="ACTIVE",
        origin="Stop 1A",
        destination="Campus",
        progress_percent=40.0,
        total_distance_m=10000.0,
        distance_travelled_m=4000.0,
        current_segment=2,
        current_speed_kmh=30.0,
        recent_avg_speed_kmh=30.0,
        gps_freshness="LIVE",
        remaining_distance_m=2000.0,
        stops_before_assigned_stop=2,
        next_stop="Stop 1C",
        prediction_revision="rev1",
    )
    pts = [
        JourneyPointOut(
            point_id=stop_id,
            point_type="PASSENGER_STOP",
            display_name="Stop 1A",
            distance_along_route_m=0.0,
            scheduled_arrival=now + timedelta(minutes=10),
            predicted_arrival=now + timedelta(minutes=12),
            status="UPCOMING",
            is_assigned_stop=True,
        )
    ]

    # Moving slowly (< 50% of 30 km/h)
    slow_j = base_journey.model_copy(update={"recent_avg_speed_kmh": 10.0, "current_speed_kmh": 10.0})
    a_slow = build_journey_assistant(
        journey=slow_j,
        route_points=pts,
        recent_speeds_with_ts=[(10.0, now), (10.0, now - timedelta(seconds=10))],
        hist_segment_speed_kmh=30.0,
        assigned_eta_predicted=now + timedelta(minutes=12),
        assigned_eta_delay_min=2.0,
        assigned_eta_delayed=False,
        near_verified_stop=False,
        now=now,
    )
    assert a_slow.status_code == "MOVING_SLOWLY"

    # Temporarily stopped >= 30s
    stop_j = base_journey.model_copy(update={"recent_avg_speed_kmh": 0.0, "current_speed_kmh": 0.0})
    a_stop = build_journey_assistant(
        journey=stop_j,
        route_points=pts,
        recent_speeds_with_ts=[(0.0, now), (0.0, now - timedelta(seconds=35))],
        hist_segment_speed_kmh=30.0,
        assigned_eta_predicted=now + timedelta(minutes=12),
        assigned_eta_delay_min=2.0,
        assigned_eta_delayed=False,
        near_verified_stop=False,
        now=now,
    )
    assert a_stop.status_code == "TEMPORARILY_STOPPED"

    # Waiting at verified stop
    a_wait = build_journey_assistant(
        journey=stop_j,
        route_points=pts,
        recent_speeds_with_ts=[(0.0, now)],
        hist_segment_speed_kmh=30.0,
        assigned_eta_predicted=now + timedelta(minutes=12),
        assigned_eta_delay_min=2.0,
        assigned_eta_delayed=False,
        near_verified_stop=True,
        now=now,
    )
    assert a_wait.status_code == "WAITING_AT_STOP"

    # Approaching assigned stop (<= 500m)
    app_j = base_journey.model_copy(update={"remaining_distance_m": 350.0})
    a_app = build_journey_assistant(
        journey=app_j,
        route_points=pts,
        recent_speeds_with_ts=[(25.0, now)],
        hist_segment_speed_kmh=30.0,
        assigned_eta_predicted=now + timedelta(minutes=2),
        assigned_eta_delay_min=0.0,
        assigned_eta_delayed=False,
        near_verified_stop=False,
        now=now,
    )
    assert a_app.status_code == "APPROACHING_ASSIGNED_STOP"

    # Quick questions
    for intent in (
        "WHERE_IS_MY_BUS",
        "WHEN_WILL_IT_ARRIVE",
        "WHY_IS_IT_LATE",
        "WHEN_SHOULD_I_GET_READY",
        "WHY_IS_LOCATION_NOT_UPDATING",
        "HAS_BUS_ARRIVED",
        "WHAT_IS_NEXT_STOP",
    ):
        ans = answer_quick_question(
            intent=intent,  # type: ignore[arg-type]
            journey=base_journey,
            route_points=pts,
            assistant=a_app,
            now=now,
        )
        assert ans.answer
        assert ans.tamil_message_key.startswith("ta.")


def test_parent_journey_api_and_cross_parent_isolation(
    client: TestClient, db_session: Session
) -> None:
    sched_am = db_session.scalar(
        select(Schedule).where(Schedule.schedule_code == "SCH-AM-01")
    )
    assert sched_am is not None

    db_session.query(GpsRecord).delete()
    db_session.query(Trip).delete()
    db_session.commit()

    trip = create_trip_from_schedule(
        db_session,
        school_id=sched_am.school_id,
        schedule_id=sched_am.id,
        service_date=date(2026, 12, 20),
        actor_user_id=None,
        request_id="test-e1-api",
        auto_start=True,
        simulation_mode="DEMONSTRATION",
    )

    _login(client, "parent1@ps10-demo.example", settings.SEED_PARENT_PASSWORD)
    j_res = client.get(f"/api/v1/parent/trips/{trip.id}/journey")
    assert j_res.status_code == 200
    assert j_res.json()["journey"]["trip_id"] == str(trip.id)

    qa_res = client.get(
        f"/api/v1/parent/trips/{trip.id}/assistant/ask?intent=WHERE_IS_MY_BUS"
    )
    assert qa_res.status_code == 200
    assert "BUS-01" in qa_res.json()["answer"]

    # Parent 2 (unrelated route) is denied
    _login(client, "parent2@ps10-demo.example", settings.SEED_PARENT_PASSWORD)
    deny_res = client.get(f"/api/v1/parent/trips/{trip.id}/journey")
    assert deny_res.status_code in (403, 404)

    transition_trip_status(
        db_session,
        trip=trip,
        new_status=TripStatus.CANCELLED,
        actor_user_id=None,
        request_id="cleanup-e1-api",
    )


def test_morning_depot_school_destination_v2_and_evening_preserved(
    db_session: Session,
) -> None:
    from pathlib import Path
    from app.ml.runtime_service import RuntimeMlService
    from app.simulator.engine import GpsSimulationEngine

    # Verify V2 model artifacts load cleanly
    v2_svc = RuntimeMlService()
    assert v2_svc.initialize(Path("/app/artifacts/models_v2")) is True
    assert v2_svc.model_version == "v2.0.0-e1.1"

    sched_am = db_session.scalar(
        select(Schedule).where(Schedule.schedule_code == "SCH-AM-01")
    )
    depot = db_session.scalar(select(Stop).where(Stop.stop_code == "STP-DEPOT"))
    stop1 = db_session.scalar(select(Stop).where(Stop.stop_code == "STP-01-1"))
    school_stop = db_session.scalar(select(Stop).where(Stop.stop_code == "STP-SCHOOL"))
    assert sched_am is not None and depot is not None and stop1 is not None and school_stop is not None
    assert (depot.latitude, depot.longitude) != (stop1.latitude, stop1.longitude)

    db_session.query(GpsRecord).delete()
    db_session.query(Trip).delete()
    db_session.commit()

    am_trip = create_trip_from_schedule(
        db_session,
        school_id=sched_am.school_id,
        schedule_id=sched_am.id,
        service_date=date(2026, 12, 20),
        actor_user_id=None,
        request_id="test-v2-am",
        auto_start=True,
        simulation_mode="DEMONSTRATION",
    )
    engine = GpsSimulationEngine(seed=42)
    sim_state = engine.attach_active_trip(db_session, am_trip)
    # Morning bus physically starts at Depot, not Stop 1
    assert abs(sim_state.latitude - depot.latitude) < 1e-5
    assert abs(sim_state.longitude - depot.longitude) < 1e-5
    assert len(sim_state.waypoints) == 7

    # Advance 10s from Depot towards Stop 1
    obs1 = engine.advance_bus(am_trip.bus_id, dt_seconds=10.0, now=datetime.now(timezone.utc))
    assert obs1 is not None
    assert (obs1.latitude, obs1.longitude) != (depot.latitude, depot.longitude)

    am_journey = build_smart_journey(
        db_session, trip=am_trip, assigned_stop_id=stop1.id
    )
    assert am_journey.journey.origin == "Coimbatore Central Bus Depot (Synthetic Origin)"
    assert am_journey.journey.destination == "Coimbatore Synthetic Academy Campus"
    passenger_pts = [p for p in am_journey.route_points if p.point_type == "PASSENGER_STOP"]
    landmark_pts = [p for p in am_journey.route_points if p.point_type == "LANDMARK"]
    assert len(passenger_pts) == 5
    assert len(landmark_pts) == 2
    assert any(p.is_assigned_stop for p in passenger_pts)

    # Morning TripStop includes School (seq 6) so school arrival is verified before completion
    am_stops = db_session.scalars(
        select(TripStop)
        .where(TripStop.trip_id == am_trip.id)
        .order_by(TripStop.stop_sequence.asc())
    ).all()
    assert len(am_stops) == 6
    assert am_stops[-1].stop_id == school_stop.id

    transition_trip_status(
        db_session,
        trip=am_trip,
        new_status=TripStatus.CANCELLED,
        actor_user_id=None,
        request_id="cleanup-v2-am",
    )

    # Evening preserves School -> Stop5..Stop1 (6 waypoints, excluding Depot)
    sched_pm = db_session.scalar(
        select(Schedule).where(Schedule.schedule_code == "SCH-PM-01")
    )
    assert sched_pm is not None
    pm_trip = create_trip_from_schedule(
        db_session,
        school_id=sched_pm.school_id,
        schedule_id=sched_pm.id,
        service_date=date(2026, 12, 20),
        actor_user_id=None,
        request_id="test-v2-pm",
        auto_start=True,
        simulation_mode="DEMONSTRATION",
    )
    pm_state = engine.attach_active_trip(db_session, pm_trip)
    assert len(pm_state.waypoints) == 6
    assert abs(pm_state.latitude - school_stop.latitude) < 1e-5
    assert abs(pm_state.longitude - school_stop.longitude) < 1e-5
    transition_trip_status(
        db_session,
        trip=pm_trip,
        new_status=TripStatus.CANCELLED,
        actor_user_id=None,
        request_id="cleanup-v2-pm",
    )
