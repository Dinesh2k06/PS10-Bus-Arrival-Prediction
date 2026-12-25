"""Lightweight in-process background runner for single-instance free-tier deployments.

Replaces separate Celery Worker + Celery Beat processes when ENABLE_EMBEDDED_WORKER=true
(e.g., Render Free 512 MB instance) while leaving local/VM Celery setups untouched.
"""

from __future__ import annotations

import asyncio
import logging

from app.core.config import settings
from app.workers.tasks import (
    cleanup_inactive_trip_caches_task,
    monitor_gps_freshness_task,
    process_outbox_task,
)

logger = logging.getLogger(__name__)


class EmbeddedWorkerRunner:
    def __init__(self) -> None:
        self._task: asyncio.Task[None] | None = None
        self._stop_event: asyncio.Event | None = None

    def start(self) -> None:
        if not settings.ENABLE_EMBEDDED_WORKER:
            return
        if self._task is not None and not self._task.done():
            return
        self._stop_event = asyncio.Event()
        self._task = asyncio.create_task(self._run_loop(), name="ps10-embedded-worker")
        logger.info(
            "Started embedded background worker (interval=%ss)",
            settings.EMBEDDED_WORKER_INTERVAL_SECONDS,
        )

    async def stop(self) -> None:
        if self._stop_event is not None:
            self._stop_event.set()
        if self._task is not None:
            try:
                await asyncio.wait_for(self._task, timeout=5.0)
            except asyncio.TimeoutError:
                self._task.cancel()
            except Exception:
                pass
            self._task = None

    async def _run_loop(self) -> None:
        assert self._stop_event is not None
        interval = max(5, settings.EMBEDDED_WORKER_INTERVAL_SECONDS)
        elapsed_for_cleanup = 0

        while not self._stop_event.is_set():
            try:
                await asyncio.to_thread(monitor_gps_freshness_task)
                await asyncio.to_thread(process_outbox_task)
                elapsed_for_cleanup += interval
                if elapsed_for_cleanup >= 300:
                    elapsed_for_cleanup = 0
                    await asyncio.to_thread(cleanup_inactive_trip_caches_task)
            except Exception as exc:
                logger.warning("Embedded background worker tick failed: %s", exc)

            try:
                await asyncio.wait_for(self._stop_event.wait(), timeout=float(interval))
            except asyncio.TimeoutError:
                continue


embedded_worker = EmbeddedWorkerRunner()
