import enum
import math
from datetime import datetime, timezone

from app.core.config import settings

EARTH_RADIUS_KM = 6371.0088


class GpsFreshness(str, enum.Enum):
    LIVE = "LIVE"
    STALE = "STALE"
    EXTENDED_OUTAGE = "EXTENDED_OUTAGE"
    UNAVAILABLE = "UNAVAILABLE"


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Compute great-circle distance in kilometers between two WGS84 points."""
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)

    a = (
        math.sin(dphi / 2.0) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2.0) ** 2
    )
    c = 2.0 * math.atan2(math.sqrt(a), math.sqrt(1.0 - a))
    return EARTH_RADIUS_KM * c


def interpolate_point(
    lat1: float, lon1: float, lat2: float, lon2: float, fraction: float
) -> tuple[float, float]:
    """Linearly interpolate coordinates along a segment (fraction clamped to 0..1)."""
    t = max(0.0, min(1.0, fraction))
    return (lat1 + (lat2 - lat1) * t, lon1 + (lon2 - lon1) * t)


def get_directional_geometry_points(geometry_points: list, shift: object) -> list:
    """Return ordered RouteGeometry points for MORNING (Depot->Stops->School) or EVENING (School->Stops)."""
    ordered = sorted(geometry_points, key=lambda g: g.point_sequence)
    shift_val = getattr(shift, "value", str(shift))
    if shift_val == "EVENING":
        # Exclude morning Depot (index 0) when 7-point V2 geometry is present; preserve evening route
        base = ordered[1:] if len(ordered) >= 7 else ordered
        return list(reversed(base))
    return ordered


def compute_freshness(
    last_recorded_at: datetime | None, now: datetime | None = None
) -> tuple[GpsFreshness, float | None]:
    """Classify GPS freshness from the last valid observation timestamp."""
    if last_recorded_at is None:
        return GpsFreshness.UNAVAILABLE, None

    ref_now = now or datetime.now(timezone.utc)
    if last_recorded_at.tzinfo is None:
        last_recorded_at = last_recorded_at.replace(tzinfo=timezone.utc)

    age_seconds = max(0.0, (ref_now - last_recorded_at).total_seconds())
    if age_seconds <= settings.GPS_FRESHNESS_LIVE_SECONDS:
        return GpsFreshness.LIVE, age_seconds
    if age_seconds <= settings.GPS_FRESHNESS_STALE_SECONDS:
        return GpsFreshness.STALE, age_seconds
    if age_seconds <= settings.GPS_FRESHNESS_OUTAGE_SECONDS:
        return GpsFreshness.EXTENDED_OUTAGE, age_seconds
    return GpsFreshness.UNAVAILABLE, age_seconds
