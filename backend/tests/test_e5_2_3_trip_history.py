from datetime import date

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models import Schedule, Trip, TripStatus
from app.services.trip_service import create_trip_from_schedule, transition_trip_status


def _login(client: TestClient, email: str, password: str) -> None:
    res = client.post(
        "/api/v1/auth/login", json={"email": email, "password": password}
    )
    assert res.status_code == 200


def test_admin_trips_history_returns_demonstration_and_realtime_trips(
    client: TestClient, db_session: Session
) -> None:
    _login(client, "admin@ps10-demo.example", settings.SEED_ADMIN_PASSWORD)

    sched1 = db_session.scalar(
        select(Schedule).where(Schedule.schedule_code == "SCH-AM-01")
    )
    sched2 = db_session.scalar(
        select(Schedule).where(Schedule.schedule_code == "SCH-PM-01")
    )
    assert sched1 is not None and sched2 is not None

    db_session.query(Trip).delete()
    db_session.commit()

    t_demo = create_trip_from_schedule(
        db_session,
        school_id=sched1.school_id,
        schedule_id=sched1.id,
        service_date=date.today(),
        actor_user_id=None,
        request_id="test-e5-2-3-demo",
        auto_start=True,
        simulation_mode="DEMONSTRATION",
    )
    transition_trip_status(
        db_session,
        trip=t_demo,
        new_status=TripStatus.COMPLETED,
        actor_user_id=None,
        request_id="test-e5-2-3-demo-complete",
    )
    create_trip_from_schedule(
        db_session,
        school_id=sched2.school_id,
        schedule_id=sched2.id,
        service_date=date.today(),
        actor_user_id=None,
        request_id="test-e5-2-3-rt",
        auto_start=True,
        simulation_mode="REAL_TIME",
    )

    res_all = client.get("/api/v1/admin/trips?limit=100")
    assert res_all.status_code == 200
    items = res_all.json()
    assert len(items) == 2
    modes = {i["simulation_mode"] for i in items}
    assert modes == {"DEMONSTRATION", "REAL_TIME"}
    assert all(i["operating_date"] == str(date.today()) for i in items)

    res_completed = client.get("/api/v1/admin/trips?status_filter=COMPLETED&limit=100")
    assert res_completed.status_code == 200
    assert len(res_completed.json()) == 1
    assert res_completed.json()[0]["status"] == "COMPLETED"
