import logging
import time
from threading import Lock

from app.core.config import settings
from app.core.redis_client import get_redis_client

logger = logging.getLogger(__name__)

# In-memory fallback only used when Redis is unreachable (e.g., isolated unit tests)
_memory_attempts: dict[str, list[float]] = {}
_memory_lock = Lock()


def _rate_limit_key(identifier: str) -> str:
    return f"auth:ratelimit:{identifier}"


def is_login_rate_limited(identifier: str) -> bool:
    """Return True if the identifier has exceeded the login attempt threshold."""
    max_attempts = settings.LOGIN_RATE_LIMIT_MAX_ATTEMPTS
    window = settings.LOGIN_RATE_LIMIT_WINDOW_SECONDS
    key = _rate_limit_key(identifier)

    try:
        client = get_redis_client()
        try:
            current = client.get(key)
            return current is not None and int(current) >= max_attempts
        finally:
            client.close()
    except Exception as exc:
        logger.debug("Redis rate-limit check fallback to memory: %s", exc)
        now = time.monotonic()
        with _memory_lock:
            timestamps = [t for t in _memory_attempts.get(key, []) if now - t < window]
            _memory_attempts[key] = timestamps
            return len(timestamps) >= max_attempts


def record_failed_login(identifier: str) -> None:
    """Increment failed login counter for the identifier."""
    window = settings.LOGIN_RATE_LIMIT_WINDOW_SECONDS
    key = _rate_limit_key(identifier)

    try:
        client = get_redis_client()
        try:
            count = client.incr(key)
            if count == 1:
                client.expire(key, window)
        finally:
            client.close()
    except Exception as exc:
        logger.debug("Redis rate-limit record fallback to memory: %s", exc)
        now = time.monotonic()
        with _memory_lock:
            timestamps = [t for t in _memory_attempts.get(key, []) if now - t < window]
            timestamps.append(now)
            _memory_attempts[key] = timestamps


def clear_login_rate_limit(identifier: str) -> None:
    """Clear failed login counter on successful authentication."""
    key = _rate_limit_key(identifier)
    try:
        client = get_redis_client()
        try:
            client.delete(key)
        finally:
            client.close()
    except Exception:
        with _memory_lock:
            _memory_attempts.pop(key, None)
