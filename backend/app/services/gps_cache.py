import json
import logging
import uuid
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.redis_client import get_redis_client
from app.models import GpsRecord, GpsValidationStatus

logger = logging.getLogger(__name__)

# Atomic Lua script: updates latest GPS key only if incoming (recorded_at_ms, sequence_number)
# is strictly newer than the stored value.
_ATOMIC_GPS_UPDATE_LUA = """
local key = KEYS[1]
local new_ts = tonumber(ARGV[1])
local new_seq = tonumber(ARGV[2])
local payload = ARGV[3]
local ttl = tonumber(ARGV[4])

local existing = redis.call('GET', key)
if existing then
    local ok, data = pcall(cjson.decode, existing)
    if ok and data then
        local cur_ts = tonumber(data['recorded_at_ms']) or 0
        local cur_seq = tonumber(data['sequence_number']) or -1
        if new_ts < cur_ts or (new_ts == cur_ts and new_seq <= cur_seq) then
            return 0
        end
    end
end

redis.call('SET', key, payload, 'EX', ttl)
return 1
"""

CACHE_TTL_SECONDS = 3600


def latest_gps_key(trip_id: uuid.UUID | str) -> str:
    return f"trip:latest_gps:{trip_id}"


def trip_stream_channel(trip_id: uuid.UUID | str) -> str:
    return f"trip:stream:{trip_id}"


def _record_to_dict(record: GpsRecord) -> dict[str, Any]:
    rec_dt = record.recorded_at
    if rec_dt.tzinfo is None:
        rec_dt = rec_dt.replace(tzinfo=timezone.utc)
    rcv_dt = record.received_at
    if rcv_dt.tzinfo is None:
        rcv_dt = rcv_dt.replace(tzinfo=timezone.utc)

    return {
        "bus_id": str(record.bus_id),
        "trip_id": str(record.trip_id),
        "latitude": record.latitude,
        "longitude": record.longitude,
        "speed_kmh": record.speed_kmh,
        "recorded_at": rec_dt.isoformat(),
        "recorded_at_ms": int(rec_dt.timestamp() * 1000),
        "received_at": rcv_dt.isoformat(),
        "sequence_number": record.sequence_number,
    }


def update_latest_gps_cache(record: GpsRecord) -> bool:
    """Atomically update Redis latest GPS cache if record is newer than cached."""
    payload = _record_to_dict(record)
    key = latest_gps_key(record.trip_id)
    try:
        client = get_redis_client()
        try:
            updated = client.eval(
                _ATOMIC_GPS_UPDATE_LUA,
                1,
                key,
                str(payload["recorded_at_ms"]),
                str(payload["sequence_number"]),
                json.dumps(payload),
                str(CACHE_TTL_SECONDS),
            )
            return bool(updated)
        finally:
            client.close()
    except Exception as exc:
        logger.warning("Redis cache update skipped (unavailable): %s", exc)
        return False


def get_latest_gps_from_cache(trip_id: uuid.UUID | str) -> dict[str, Any] | None:
    """Fetch latest verified GPS snapshot from Redis, or None on miss/error."""
    try:
        client = get_redis_client()
        try:
            raw = client.get(latest_gps_key(trip_id))
            if raw:
                return json.loads(raw)
        finally:
            client.close()
    except Exception as exc:
        logger.warning("Redis cache read failed: %s", exc)
    return None


def get_latest_gps_with_fallback(
    trip_id: uuid.UUID, db: Session
) -> dict[str, Any] | None:
    """Return latest verified GPS from Redis, falling back to PostgreSQL on miss."""
    cached = get_latest_gps_from_cache(trip_id)
    if cached is not None:
        return cached

    latest = db.scalar(
        select(GpsRecord)
        .where(
            GpsRecord.trip_id == trip_id,
            GpsRecord.validation_status == GpsValidationStatus.ACCEPTED,
        )
        .order_by(GpsRecord.recorded_at.desc(), GpsRecord.sequence_number.desc())
        .limit(1)
    )
    if latest is None:
        return None

    update_latest_gps_cache(latest)
    return _record_to_dict(latest)


def invalidate_trip_gps_cache(trip_id: uuid.UUID | str) -> None:
    """Remove latest GPS cache entry when a trip is no longer active."""
    try:
        client = get_redis_client()
        try:
            client.delete(latest_gps_key(trip_id))
        finally:
            client.close()
    except Exception as exc:
        logger.warning("Redis cache invalidation skipped: %s", exc)


def publish_trip_event(
    trip_id: uuid.UUID | str, event_type: str, data: dict[str, Any]
) -> None:
    """Publish a real-time trip event to Redis Pub/Sub for SSE subscribers."""
    message = json.dumps({"event": event_type, "data": data})
    try:
        client = get_redis_client()
        try:
            client.publish(trip_stream_channel(trip_id), message)
        finally:
            client.close()
    except Exception as exc:
        logger.warning("Redis Pub/Sub publish skipped: %s", exc)
