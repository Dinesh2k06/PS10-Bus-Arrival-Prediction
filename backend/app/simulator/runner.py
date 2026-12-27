import asyncio
import logging
import uuid
from datetime import datetime, timezone

from sqlalchemy import select

from app.core.config import settings
from app.core.database import SessionLocal
from app.core.redis_client import get_redis_client
from app.core.rls import clear_rls_context, set_school_rls_context
from app.models import School, Trip, TripStatus
from app.services.geo import compute_freshness
from app.services.gps_cache import get_latest_gps_with_fallback, publish_trip_event
from app.simulator.engine import sim_engine

logger = logging.getLogger(__name__)

LEADER_LOCK_KEY = "sim:leader_lock"
LEADER_LOCK_TTL_SEC = 25


class SimulatorRunner:
    """Managed background loop for 10s live GPS simulation & freshness monitoring."""

    def __init__(self) -> None:
        self._instance_id = str(uuid.uuid4())
        self._task: asyncio.Task | None = None
        self._stop_event = asyncio.Event()
        self.last_tick_at: datetime | None = None
        self.last_successful_tick_at: datetime | None = None
        self.last_successful_gps_ingest_at: datetime | None = None
        self.consecutive_errors: int = 0
        self.last_error: str | None = None

    def _acquire_or_renew_lock(self) -> bool:
        try:
            client = get_redis_client()
            try:
                current = client.get(LEADER_LOCK_KEY)
                if current is None:
                    return bool(
                        client.set(
                            LEADER_LOCK_KEY,
                            self._instance_id,
                            nx=True,
                            ex=LEADER_LOCK_TTL_SEC,
                        )
                    )
                if current == self._instance_id:
                    client.expire(LEADER_LOCK_KEY, LEADER_LOCK_TTL_SEC)
                    return True
                return False
            finally:
                client.close()
        except Exception:
            # Allow single-process fallback if Redis is temporarily unavailable
            return True

    def _release_lock(self) -> None:
        try:
            client = get_redis_client()
            try:
                if client.get(LEADER_LOCK_KEY) == self._instance_id:
                    client.delete(LEADER_LOCK_KEY)
            finally:
                client.close()
        except Exception:
            pass

    def _sync_active_trips(self) -> None:
        """Recover active trips into sim_engine after backend restart (RLS-safe)."""
        if SessionLocal is None:
            return
        with SessionLocal() as db:
            school_ids = db.scalars(select(School.id)).all()
            active_trips: list[Trip] = []
            try:
                for sid in school_ids:
                    set_school_rls_context(db, sid)
                    school_trips = db.scalars(
                        select(Trip).where(
                            Trip.school_id == sid,
                            Trip.status == TripStatus.ACTIVE,
                        )
                    ).all()
                    active_trips.extend(school_trips)
                    for trip in school_trips:
                        if sim_engine.get_state(trip.bus_id) is None:
                            try:
                                sim_engine.attach_active_trip(db, trip)
                            except Exception as exc:
                                logger.warning(
                                    "Could not recover trip %s: %s", trip.id, exc
                                )
            finally:
                clear_rls_context(db)

            active_bus_ids = {t.bus_id for t in active_trips}
            for bus_id in [s.bus_id for s in sim_engine.list_states()]:
                if bus_id not in active_bus_ids:
                    sim_engine.remove_bus(bus_id)

    def _tick_once(self) -> None:
        if SessionLocal is None:
            return
        now = datetime.now(timezone.utc)
        self.last_tick_at = now
        self._sync_active_trips()
        tick_errors = 0
        ingested_any = False

        with SessionLocal() as db:
            for state in list(sim_engine.list_states()):
                if state.completed:
                    continue
                try:
                    set_school_rls_context(db, state.school_id)
                    result = sim_engine.step_bus_and_ingest(
                        db,
                        state.bus_id,
                        dt_seconds=settings.GPS_SIMULATION_INTERVAL_SECONDS,
                        now=now,
                    )
                    if result is not None and result.status == "ACCEPTED":
                        ingested_any = True
                    # Publish freshness update even when GPS is disconnected
                    if not state.gps_connected:
                        latest = get_latest_gps_with_fallback(state.trip_id, db)
                        last_ts = (
                            datetime.fromisoformat(latest["recorded_at"])
                            if latest
                            else None
                        )
                        freshness, age_sec = compute_freshness(last_ts, now)
                        publish_trip_event(
                            state.trip_id,
                            "freshness_update",
                            {
                                "trip_id": str(state.trip_id),
                                "freshness": freshness.value,
                                "age_seconds": age_sec,
                            },
                        )
                except Exception as exc:
                    tick_errors += 1
                    self.last_error = f"{type(exc).__name__}"
                    logger.warning(
                        "Simulator tick error for bus %s: %s", state.bus_id, exc
                    )
                    try:
                        db.rollback()
                    except Exception:
                        pass
                finally:
                    clear_rls_context(db)

        if tick_errors > 0:
            self.consecutive_errors += tick_errors
        else:
            self.consecutive_errors = 0
            self.last_error = None
            self.last_successful_tick_at = now
            if ingested_any:
                self.last_successful_gps_ingest_at = now

    def get_diagnostics(self) -> dict[str, object]:
        tick_loop_executing = bool(self._task is not None and not self._task.done())
        active_trips = sum(1 for s in sim_engine.list_states() if not s.completed)

        if not tick_loop_executing:
            status = "Unavailable"
            detail = "Simulator background loop is not running"
        elif self.consecutive_errors > 0:
            status = "Degraded"
            detail = (
                f"{self.consecutive_errors} recent tick error(s)"
                + (f" ({self.last_error})" if self.last_error else "")
            )
        elif active_trips == 0:
            status = "Idle"
            detail = "Tick loop active; 0 active simulation trips"
        else:
            status = "Healthy"
            detail = f"Tick loop active; {active_trips} active trip(s)"

        return {
            "status": status,
            "detail": detail,
            "runner_initialized": True,
            "tick_loop_executing": tick_loop_executing,
            "active_simulation_trips": active_trips,
            "last_successful_tick_at": (
                self.last_successful_tick_at.isoformat()
                if self.last_successful_tick_at
                else None
            ),
            "last_successful_gps_ingest_at": (
                self.last_successful_gps_ingest_at.isoformat()
                if self.last_successful_gps_ingest_at
                else None
            ),
            "recent_error_count": self.consecutive_errors,
            "last_error": self.last_error,
        }

    async def _run_loop(self) -> None:
        logger.info("SimulatorRunner started (instance=%s)", self._instance_id)
        while not self._stop_event.is_set():
            try:
                if self._acquire_or_renew_lock():
                    await asyncio.to_thread(self._tick_once)
            except Exception as exc:
                self.consecutive_errors += 1
                self.last_error = f"{type(exc).__name__}"
                logger.warning("Simulator loop error: %s", exc)

            try:
                await asyncio.wait_for(
                    self._stop_event.wait(),
                    timeout=settings.GPS_SIMULATION_INTERVAL_SECONDS,
                )
            except asyncio.TimeoutError:
                pass

        self._release_lock()
        logger.info("SimulatorRunner stopped (instance=%s)", self._instance_id)

    def start(self) -> None:
        if settings.ENVIRONMENT == "test":
            return
        if self._task is None or self._task.done():
            self._stop_event.clear()
            self._task = asyncio.create_task(self._run_loop())

    async def stop(self) -> None:
        self._stop_event.set()
        if self._task is not None:
            try:
                await asyncio.wait_for(self._task, timeout=5.0)
            except asyncio.TimeoutError:
                self._task.cancel()


sim_runner = SimulatorRunner()
