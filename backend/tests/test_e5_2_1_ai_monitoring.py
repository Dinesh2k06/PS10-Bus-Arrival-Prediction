from datetime import date, datetime, timedelta, timezone

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models import EtaPrediction, Schedule, Trip, TripStop
from app.services.trip_service import create_trip_from_schedule


def _login(client: TestClient, email: str, password: str) -> None:
    res = client.post(
        "/api/v1/auth/login", json={"email": email, "password": password}
    )
    assert res.status_code == 200


def test_offline_analytics_returns_v2_and_v1_overall_metrics(
    client: TestClient,
) -> None:
    _login(client, "admin@ps10-demo.example", settings.SEED_ADMIN_PASSWORD)
    res = client.get("/api/v1/admin/ai/offline-analytics")
    assert res.status_code == 200
    body = res.json()

    v2 = body["v2_evaluation"]
    assert v2 is not None
    assert v2["overall"]["lgbm"]["mae_min"] > 0
    assert v2["overall"]["baseline"]["mae_min"] > 0
    assert v2["overall"]["mae_improvement_pct"] > 0
    assert v2["by_distance"]["short_le_3000m"]["lgbm"]["mae_min"] > 0
    assert v2["by_direction"]["MORNING"]["lgbm"]["mae_min"] > 0
    assert v2["by_direction"]["EVENING"]["lgbm"]["mae_min"] > 0

    v1 = body["v1_evaluation"]
    assert v1 is not None
    assert v1["overall"]["lgbm"]["mae_min"] > 0


def test_runtime_monitoring_selects_latest_prediction_at_least_60s_before_arrival(
    client: TestClient, db_session: Session
) -> None:
    _login(client, "admin@ps10-demo.example", settings.SEED_ADMIN_PASSWORD)

    sched = db_session.scalar(
        select(Schedule).where(Schedule.schedule_code == "SCH-AM-01")
    )
    assert sched is not None

    db_session.query(EtaPrediction).delete()
    db_session.query(Trip).delete()
    db_session.commit()

    trip = create_trip_from_schedule(
        db_session,
        school_id=sched.school_id,
        schedule_id=sched.id,
        service_date=date.today(),
        actor_user_id=None,
        request_id="test-e5-2-1-runtime",
        auto_start=True,
        simulation_mode="DEMONSTRATION",
    )
    stops = db_session.scalars(
        select(TripStop)
        .where(TripStop.trip_id == trip.id)
        .order_by(TripStop.stop_sequence.asc())
    ).all()
    assert len(stops) >= 5

    now = datetime.now(timezone.utc)
    for idx, ts in enumerate(stops[:5]):
        actual_at = now - timedelta(minutes=10 - idx)
        ts.actual_arrival_at = actual_at
        # Near-arrival (-10s) prediction must NOT mask the eligible -90s prediction
        db_session.add(
            EtaPrediction(
                school_id=trip.school_id,
                trip_id=trip.id,
                target_stop_id=ts.stop_id,
                model_version="v2.0.0-e1.1",
                prediction_timestamp=actual_at - timedelta(seconds=10),
                predicted_arrival=actual_at,
                predicted_remaining_seconds=10.0,
                prediction_method="LIGHTGBM",
                gps_freshness="LIVE",
                qualitative_confidence="HIGH",
            )
        )
        # Eligible (-90s) prediction with 2-minute error
        db_session.add(
            EtaPrediction(
                school_id=trip.school_id,
                trip_id=trip.id,
                target_stop_id=ts.stop_id,
                model_version="v2.0.0-e1.1",
                prediction_timestamp=actual_at - timedelta(seconds=90),
                predicted_arrival=actual_at + timedelta(minutes=2),
                predicted_remaining_seconds=210.0,
                prediction_method="LIGHTGBM",
                gps_freshness="LIVE",
                qualitative_confidence="HIGH",
            )
        )
    db_session.commit()

    res = client.get("/api/v1/admin/ai/runtime-monitoring")
    assert res.status_code == 200
    body = res.json()
    assert body["evaluated_pairs"] == 5
    assert body["sufficient_data"] is True
    assert abs(body["runtime_mae_minutes"] - 2.0) < 0.05
    assert abs(body["runtime_bias_minutes"] - 2.0) < 0.05
