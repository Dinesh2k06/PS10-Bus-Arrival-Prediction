import logging

import redis

from app.core.config import settings

logger = logging.getLogger(__name__)


def get_redis_client() -> redis.Redis:
    """Create a Redis client configured from application settings."""
    return redis.Redis.from_url(
        settings.redis_connection_url,
        socket_connect_timeout=2,
        socket_timeout=2,
        decode_responses=True,
    )


def check_redis_connection() -> tuple[bool, str]:
    """Ping Redis to verify connectivity."""
    client: redis.Redis | None = None
    try:
        client = get_redis_client()
        if client.ping():
            return True, "connected"
        return False, "Redis PING returned false"
    except Exception as exc:
        logger.warning("Redis readiness check failed: %s", exc)
        return False, str(exc)
    finally:
        if client is not None:
            client.close()
