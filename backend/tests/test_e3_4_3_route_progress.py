from datetime import date, datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import (
    GpsRecord,
    GpsValidationStatus,
    Schedule,
    Stop,
    Trip,
    TripStatus,
    TripStop,
)
from app.services.geo import get_directional_geometry_points
from app.services.journey_service import build_smart_journey
from app.services.trip_service import create_trip_from_schedule, transition_trip_status


def test_morning_and_evening_directional_geometry_and_monotonic_progress(
    db_session: Session,
) -> None:
    sched_am = db_session.scalar(
        select(Schedule).where(Schedule.schedule_code == "SCH-AM-01")
    )
    sched_pm = db_session.scalar(
        select(Schedule).where(Schedule.schedule_code == "SCH-PM-01")
    )
    depot = db_session.scalar(select(Stop).where(Stop.stop_code == "STP-DEPOT"))
    school = db_session.scalar(select(Stop).where(Stop.stop_code == "STP-SCHOOL"))
    assert sched_am is not None and sched_pm is not None
    assert depot is not None and school is not None

    am_pts = get_directional_geometry_points(
        sched_am.route.geometry_points, sched_am.shift
    )
    pm_pts = get_directional_geometry_points(
        sched_pm.route.geometry_points, sched_pm.shift
    )

    # Morning: Depot -> 5 Pickup Stops -> School (7 points)
    assert len(am_pts) == 7
    assert abs(am_pts[0].latitude - depot.latitude) < 1e-4
    assert abs(am_pts[-1].latitude - school.latitude) < 1e-4

    # Evening: School -> 5 Drop-off Stops (6 points, excluding Depot)
    assert len(pm_pts) == 6
    assert abs(pm_pts[0].latitude - school.latitude) < 1e-4

    db_session.query(GpsRecord).delete()
    db_session.query(Trip).delete()
    db_session.commit()

    trip = create_trip_from_schedule(
        db_session,
        school_id=sched_am.school_id,
        schedule_id=sched_am.id,
        service_date=date.today(),
        actor_user_id=None,
        request_id="test-e3-4-3",
        auto_start=True,
        simulation_mode="DEMONSTRATION",
    )

    first_stop = db_session.scalar(
        select(TripStop)
        .where(TripStop.trip_id == trip.id)
        .order_by(TripStop.stop_sequence.asc())
    )
    assert first_stop is not None

    now = datetime.now(timezone.utc)
    # 1. At depot before any GPS
    j0 = build_smart_journey(
        db_session, trip=trip, assigned_stop_id=first_stop.stop_id, now=now
    )
    assert j0.journey.distance_travelled_m == 0.0
    assert j0.journey.remaining_distance_m is not None
    assert j0.journey.remaining_distance_m > 0.0

    # 2. Travelling from Depot (pt 0) towards Pickup Stop 1 (pt 1) at 75% along segment 0
    mid_lat = am_pts[0].latitude + 0.75 * (am_pts[1].latitude - am_pts[0].latitude)
    mid_lon = am_pts[0].longitude + 0.75 * (am_pts[1].longitude - am_pts[0].longitude)
    db_session.add(
        GpsRecord(
            school_id=trip.school_id,
            bus_id=trip.bus_id,
            trip_id=trip.id,
            sequence_number=1,
            latitude=mid_lat,
            longitude=mid_lon,
            speed_kmh=30.0,
            recorded_at=now - timedelta(seconds=10),
            received_at=now - timedelta(seconds=9),
            validation_status=GpsValidationStatus.ACCEPTED,
        )
    )
    db_session.commit()
    j1 = build_smart_journey(
        db_session, trip=trip, assigned_stop_id=first_stop.stop_id, now=now
    )
    assert 0.0 < j1.journey.distance_travelled_m < j1.journey.total_distance_m
    assert j1.journey.remaining_distance_m is not None
    assert j1.journey.remaining_distance_m > 0.0

    # 3. Late/out-of-order GPS behind current position must not regress distance_travelled_m
    back_lat = am_pts[0].latitude + 0.20 * (am_pts[1].latitude - am_pts[0].latitude)
    back_lon = am_pts[0].longitude + 0.20 * (am_pts[1].longitude - am_pts[0].longitude)
    db_session.add(
        GpsRecord(
            school_id=trip.school_id,
            bus_id=trip.bus_id,
            trip_id=trip.id,
            sequence_number=2,
            latitude=back_lat,
            longitude=back_lon,
            speed_kmh=25.0,
            recorded_at=now - timedelta(seconds=20),
            received_at=now - timedelta(seconds=2),
            validation_status=GpsValidationStatus.ACCEPTED,
        )
    )
    db_session.commit()
    j2 = build_smart_journey(db_session, trip=trip, assigned_stop_id=None, now=now)
    assert j2.journey.distance_travelled_m >= j1.journey.distance_travelled_m - 1.0

    # 4. Completed trip
    trip = transition_trip_status(
        db_session,
        trip=trip,
        new_status=TripStatus.COMPLETED,
        actor_user_id=None,
        request_id="test-e3-4-3-complete",
    )
    j3 = build_smart_journey(db_session, trip=trip, assigned_stop_id=None, now=now)
    assert j3.journey.trip_status == "COMPLETED"
