"""Celery application configured with Redis broker for background ETA & outbox tasks."""

from celery import Celery

from app.core.config import settings

celery_app = Celery(
    "ps10_workers",
    broker=settings.redis_connection_url,
    backend=settings.redis_connection_url,
    include=["app.workers.tasks"],
)

celery_app.conf.update(
    timezone="UTC",
    enable_utc=True,
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    broker_connection_retry_on_startup=True,
    worker_hijack_root_logger=False,
    beat_schedule={
        "monitor-gps-freshness-every-5s": {
            "task": "app.workers.tasks.monitor_gps_freshness_task",
            "schedule": 5.0,
        },
        "process-event-outbox-every-5s": {
            "task": "app.workers.tasks.process_outbox_task",
            "schedule": 5.0,
        },
        "cleanup-inactive-trip-caches-every-5m": {
            "task": "app.workers.tasks.cleanup_inactive_trip_caches_task",
            "schedule": 300.0,
        },
    },
)
