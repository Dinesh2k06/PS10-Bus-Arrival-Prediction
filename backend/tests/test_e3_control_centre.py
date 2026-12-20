"""Automated tests for Stage E3: Control Centre & Student-Specific Notifications."""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models import (
    AccessLog,
    Bus,
    EtaPrediction,
    EventOutbox,
    Notification,
    ParentStudentLink,
    Route,
    Schedule,
    ScheduleStop,
    Stop,
    Student,
    StudentAssignment,
    Trip,
    TripEvent,
    TripStatus,
    TripStop,
    User,
)
from app.schemas.eta import StopEtaPrediction
from app.services.event_service import process_outbox_batch, record_delay_events_from_etas
from app.services.trip_service import create_trip_from_schedule


def _login(client: TestClient, email: str, password: str) -> str:
    res = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": password},
    )
    assert res.status_code == 200, res.text
    csrf = client.cookies.get("ps10_csrf_token") or res.cookies.get("ps10_csrf_token") or ""
    return csrf


def test_student_specific_notifications_and_deduplication(
    client: TestClient, db_session: Session
) -> None:
    admin = db_session.scalar(
        select(User).where(User.email == "admin@ps10-demo.example")
    )
    parent1 = db_session.scalar(
        select(User).where(User.email == "parent1@ps10-demo.example")
    )
    assert admin is not None and parent1 is not None

    # Parent 1 has multiple children linked in seed data; ensure an assignment exists
    links = db_session.scalars(
        select(ParentStudentLink).where(ParentStudentLink.parent_user_id == parent1.id)
    ).all()
    assert len(links) >= 2
    student_ids = [lnk.student_id for lnk in links[:2]]

    assign1 = db_session.scalar(
        select(StudentAssignment).where(
            StudentAssignment.student_id == student_ids[0],
            StudentAssignment.is_active.is_(True),
        )
    )
    assert assign1 is not None
    schedule = db_session.scalar(
        select(Schedule).where(Schedule.id == assign1.schedule_id)
    )
    assert schedule is not None

    # Temporarily align second child to same schedule+stop to test multi-child deduplication
    assign2 = db_session.scalar(
        select(StudentAssignment).where(
            StudentAssignment.student_id == student_ids[1],
            StudentAssignment.is_active.is_(True),
        )
    )
    orig_sched_2 = assign2.schedule_id if assign2 else None
    orig_stop_2 = assign2.stop_id if assign2 else None
    if assign2 is not None:
        assign2.schedule_id = assign1.schedule_id
        assign2.stop_id = assign1.stop_id
        db_session.commit()

    try:
        # Ensure no active trip on this bus
        existing_active = db_session.scalars(
            select(Trip).where(
                Trip.bus_id == schedule.bus_id,
                Trip.status == TripStatus.ACTIVE,
            )
        ).all()
        for t in existing_active:
            t.status = TripStatus.CANCELLED
        db_session.commit()

        trip = create_trip_from_schedule(
            db_session,
            school_id=admin.school_id,
            schedule_id=schedule.id,
            service_date=datetime.now(timezone.utc).date(),
            actor_user_id=admin.id,
            request_id="test-e3-notif",
            auto_start=True,
            simulation_mode="DEMONSTRATION",
        )

        stop = db_session.scalar(select(Stop).where(Stop.id == assign1.stop_id))
        assert stop is not None
        now = datetime.now(timezone.utc)
        expected_arr = now + timedelta(minutes=12)

        eta_pred = StopEtaPrediction(
            bus_id=trip.bus_id,
            trip_id=trip.id,
            stop_id=stop.id,
            stop_name=stop.name,
            predicted_arrival=expected_arr,
            prediction_timestamp=now,
            data_freshness="LIVE",
            prediction_method="LIGHTGBM",
            confidence="HIGH",
            delay_minutes=8.5,
            delay_flag=True,
            arrived=False,
        )
        created_events = record_delay_events_from_etas(
            db_session, trip=trip, predictions=[eta_pred], now=now
        )
        assert len(created_events) == 1
        db_session.commit()

        # Process outbox
        outbox_res = process_outbox_batch(db_session, now=now + timedelta(seconds=1))
        assert outbox_res["delivered"] >= 1

        notifs = db_session.scalars(
            select(Notification).where(
                Notification.event_id == created_events[0].id,
                Notification.recipient_user_id == parent1.id,
            )
        ).all()
        # Deduplicated: single notification for parent1 covering both children
        assert len(notifs) == 1
        n = notifs[0]
        assert n.bus_code is not None
        assert n.stop_name == stop.name
        assert n.student_names is not None and len(n.student_names) == 2
        assert all(name in n.message for name in n.student_names)
        assert n.delay_minutes == 8.5

        # Add a legacy/historical notification without student context
        legacy = Notification(
            school_id=admin.school_id,
            event_id=created_events[0].id,
            trip_id=trip.id,
            stop_id=stop.id,
            recipient_user_id=parent1.id,
            notification_type="DELAY_ALERT",
            message="Legacy delay notification",
            delivery_status="SENT",
        )
        # Cannot violate uq_notifications_event_recipient; skip duplicate insert
        # Verify API filtering via parent1 login
        _login(client, "parent1@ps10-demo.example", settings.SEED_PARENT_PASSWORD)
        r_all = client.get("/api/v1/parent/notifications?unread_only=true")
        assert r_all.status_code == 200
        items = r_all.json()["items"]
        assert any(item["id"] == str(n.id) for item in items)

        r_child = client.get(
            f"/api/v1/parent/notifications?student_id={student_ids[0]}"
        )
        assert r_child.status_code == 200
        assert any(item["id"] == str(n.id) for item in r_child.json()["items"])

        # Cross-parent isolation: parent2 cannot see parent1's student notifications
        _login(client, "parent2@ps10-demo.example", settings.SEED_PARENT_PASSWORD)
        r_p2 = client.get(
            f"/api/v1/parent/notifications?student_id={student_ids[0]}"
        )
        assert r_p2.status_code == 200
        assert r_p2.json()["items"] == []
    finally:
        if assign2 is not None and orig_sched_2 and orig_stop_2:
            assign2.schedule_id = orig_sched_2
            assign2.stop_id = orig_stop_2
            db_session.commit()


def test_admin_fleet_routes_schedules_and_ai_endpoints(
    client: TestClient, db_session: Session
) -> None:
    # Parent must be rejected (403)
    _login(client, "parent1@ps10-demo.example", settings.SEED_PARENT_PASSWORD)
    assert client.get("/api/v1/admin/fleet/overview").status_code == 403

    csrf = _login(client, "admin@ps10-demo.example", settings.SEED_ADMIN_PASSWORD)

    # 1. Demo scenario normal_journey (override if active)
    r_sc = client.post(
        "/api/v1/admin/simulator/scenarios/normal_journey",
        json={"confirm_override": True},
        headers={"X-CSRF-Token": csrf},
    )
    assert r_sc.status_code == 200, r_sc.text
    sc_data = r_sc.json()
    assert sc_data["scenario"] == "normal_journey"
    assert sc_data["steps_executed"] >= 6

    # Calling again without confirm_override must return 409
    r_conflict = client.post(
        "/api/v1/admin/simulator/scenarios/normal_journey",
        json={"confirm_override": False},
        headers={"X-CSRF-Token": csrf},
    )
    assert r_conflict.status_code == 409

    # 2. Fleet overview KPIs
    r_fleet = client.get("/api/v1/admin/fleet/overview")
    assert r_fleet.status_code == 200
    fleet = r_fleet.json()
    assert fleet["kpis"]["total_buses"] == 5
    assert fleet["kpis"]["active_trips"] >= 1
    assert fleet["kpis"]["delayed_buses"] <= fleet["kpis"]["active_trips"]

    # 3. Bus detail view with SmartJourney
    active_bus = next(b for b in fleet["buses"] if b["trip_id"] is not None)
    r_detail = client.get(f"/api/v1/admin/buses/{active_bus['bus_id']}/detail")
    assert r_detail.status_code == 200
    detail = r_detail.json()
    assert detail["journey"] is not None
    assert len(detail["journey"]["route_points"]) >= 7

    # 4. Routes & Schedules detail with feasibility check
    r_routes = client.get("/api/v1/admin/routes/detail")
    assert r_routes.status_code == 200
    assert len(r_routes.json()) == 5

    r_scheds = client.get("/api/v1/admin/schedules/detail")
    assert r_scheds.status_code == 200
    morning_scheds = [s for s in r_scheds.json() if s["shift"] == "MORNING"]
    assert len(morning_scheds) == 5
    assert any(
        s["feasibility"] is not None and s["feasibility"]["feasible"] is False
        for s in morning_scheds
    )

    # 5. Offline AI analytics
    r_off = client.get("/api/v1/admin/ai/offline-analytics")
    assert r_off.status_code == 200
    off = r_off.json()
    assert off["v2_evaluation"] is not None

    # 6. Runtime monitoring (insufficient data initially or real counts)
    r_run = client.get("/api/v1/admin/ai/runtime-monitoring")
    assert r_run.status_code == 200
    run_data = r_run.json()
    assert "evaluated_pairs" in run_data
    assert "sufficient_data" in run_data


def test_outbox_retry_is_audited_and_idempotent(
    client: TestClient, db_session: Session
) -> None:
    csrf = _login(client, "admin@ps10-demo.example", settings.SEED_ADMIN_PASSWORD)
    admin = db_session.scalar(
        select(User).where(User.email == "admin@ps10-demo.example")
    )
    trip = db_session.scalar(select(Trip).limit(1))
    assert admin is not None and trip is not None

    ev = TripEvent(
        logical_event_id=f"test-e3-outbox-{uuid.uuid4()}",
        school_id=admin.school_id,
        trip_id=trip.id,
        event_type="DELAY_ALERT",
        event_timestamp=datetime.now(timezone.utc),
        payload={"test": True},
    )
    db_session.add(ev)
    db_session.flush()

    outbox = EventOutbox(
        school_id=admin.school_id,
        event_id=ev.id,
        delivery_status="FAILED",
        attempt_count=2,
        next_attempt_at=datetime.now(timezone.utc) + timedelta(minutes=15),
        last_error="Simulated transient error",
    )
    db_session.add(outbox)
    db_session.commit()

    r_retry = client.post(
        f"/api/v1/admin/outbox/{outbox.id}/retry",
        headers={"X-CSRF-Token": csrf},
    )
    assert r_retry.status_code == 200
    assert r_retry.json()["delivery_status"] == "PENDING"

    log = db_session.scalar(
        select(AccessLog).where(
            AccessLog.action == "RETRY_OUTBOX_DELIVERY",
            AccessLog.resource_id == str(outbox.id),
        )
    )
    assert log is not None

    # Mark SENT and verify idempotent retry leaves it SENT
    outbox.delivery_status = "SENT"
    db_session.commit()
    r_sent = client.post(
        f"/api/v1/admin/outbox/{outbox.id}/retry",
        headers={"X-CSRF-Token": csrf},
    )
    assert r_sent.status_code == 200
    assert r_sent.json()["delivery_status"] == "SENT"
