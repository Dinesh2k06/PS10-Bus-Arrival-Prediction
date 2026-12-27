"""Idempotent Celery tasks for GPS freshness monitoring, outbox delivery, and cache cleanup."""

from __future__ import annotations

import logging
import uuid
from datetime import datetime, timezone

from sqlalchemy import select

from app.core.database import SessionLocal
from app.core.redis_client import get_redis_client
from app.core.rls import clear_rls_context, set_school_rls_context
from app.models import School, Trip, TripStatus
from app.services.eta_service import (
    ETA_CACHE_KEY_PREFIX,
    compute_and_store_trip_etas,
    invalidate_eta_cache,
)
from app.services.event_service import process_outbox_batch, record_delay_events_from_etas
from app.services.geo import GpsFreshness, compute_freshness
from app.services.gps_cache import (
    get_latest_gps_with_fallback,
    invalidate_trip_gps_cache,
    publish_trip_event,
)
from app.workers.celery_app import celery_app

logger = logging.getLogger(__name__)


def _acquire_short_lock(key: str, ttl_seconds: int = 4) -> bool:
    try:
        client = get_redis_client()
        try:
            return bool(client.set(key, "1", nx=True, ex=ttl_seconds))
        finally:
            client.close()
    except Exception:
        return True


@celery_app.task(name="app.workers.tasks.monitor_gps_freshness_task")
def monitor_gps_freshness_task() -> dict[str, int]:
    """Check active trips every ~5s, update freshness, and compute fallback ETAs."""
    if not _acquire_short_lock("celery:lock:freshness", ttl_seconds=4):
        return {"skipped": 1}
    if SessionLocal is None:
        return {"checked": 0}

    now = datetime.now(timezone.utc)
    checked = 0
    fallback_updated = 0

    with SessionLocal() as db:
        school_ids = db.scalars(select(School.id)).all()
        try:
            for sid in school_ids:
                set_school_rls_context(db, sid)
                active_trips = db.scalars(
                    select(Trip).where(
                        Trip.school_id == sid,
                        Trip.status == TripStatus.ACTIVE,
                    )
                ).all()
                for trip in active_trips:
                    checked += 1
                    latest = get_latest_gps_with_fallback(trip.id, db)
                    last_ts = (
                        datetime.fromisoformat(latest["recorded_at"]) if latest else None
                    )
                    freshness, age_sec = compute_freshness(last_ts, now)
                    publish_trip_event(
                        trip.id,
                        "freshness_update",
                        {
                            "trip_id": str(trip.id),
                            "freshness": freshness.value,
                            "age_seconds": age_sec,
                            "server_time": now.isoformat(),
                        },
                    )
                    if freshness != GpsFreshness.LIVE:
                        preds = compute_and_store_trip_etas(
                            db, trip=trip, now=now, persist_rows=False
                        )
                        record_delay_events_from_etas(db, trip=trip, predictions=preds, now=now)
                        if preds:
                            fallback_updated += 1
                            publish_trip_event(
                                trip.id,
                                "eta_update",
                                {
                                    "trip_id": str(trip.id),
                                    "freshness": freshness.value,
                                    "server_time": now.isoformat(),
                                    "predictions": [p.model_dump(mode="json") for p in preds],
                                },
                            )
        finally:
            clear_rls_context(db)
    return {"checked": checked, "fallback_updated": fallback_updated}


@celery_app.task(name="app.workers.tasks.process_outbox_task")
def process_outbox_task() -> dict[str, int]:
    """Process committed outbox events and deliver deduplicated parent notifications."""
    if not _acquire_short_lock("celery:lock:outbox", ttl_seconds=4):
        return {"skipped": 1}
    if SessionLocal is None:
        return {"claimed": 0}

    with SessionLocal() as db:
        school_ids = db.scalars(select(School.id)).all()
        totals = {"claimed": 0, "sent": 0, "failed": 0}
        try:
            for sid in school_ids:
                set_school_rls_context(db, sid)
                res = process_outbox_batch(db)
                for k in totals:
                    totals[k] += int(res.get(k, 0))
        finally:
            clear_rls_context(db)
        return totals


@celery_app.task(name="app.workers.tasks.cleanup_inactive_trip_caches_task")
def cleanup_inactive_trip_caches_task() -> dict[str, int]:
    """Remove GPS and ETA Redis keys for trips that are no longer active."""
    if SessionLocal is None:
        return {"cleaned": 0}

    cleaned = 0
    active_ids: set[str] = set()
    with SessionLocal() as db:
        school_ids = db.scalars(select(School.id)).all()
        try:
            for sid in school_ids:
                set_school_rls_context(db, sid)
                for tid in db.scalars(
                    select(Trip.id).where(
                        Trip.school_id == sid,
                        Trip.status == TripStatus.ACTIVE,
                    )
                ).all():
                    active_ids.add(str(tid))
        finally:
            clear_rls_context(db)

    try:
        client = get_redis_client()
        try:
            for prefix in ("gps:latest:", ETA_CACHE_KEY_PREFIX):
                for key in client.scan_iter(match=f"{prefix}*"):
                    tid_str = key.removeprefix(prefix)
                    if tid_str not in active_ids:
                        try:
                            tid = uuid.UUID(tid_str)
                            if prefix == ETA_CACHE_KEY_PREFIX:
                                invalidate_eta_cache(tid)
                            else:
                                invalidate_trip_gps_cache(tid)
                            cleaned += 1
                        except ValueError:
                            client.delete(key)
        finally:
            client.close()
    except Exception as exc:
        logger.warning("Cache cleanup failed: %s", exc)
    return {"cleaned": cleaned}
