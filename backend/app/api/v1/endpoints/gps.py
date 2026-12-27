import hmac
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Header, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.rls import clear_rls_context, set_school_rls_context
from app.core.security import hash_token
from app.models import DeviceCredential
from app.schemas.gps import GpsIngestRequest, GpsIngestResponse
from app.services.gps_ingest import ingest_gps_observation

router = APIRouter(prefix="/gps", tags=["gps"])


def authenticate_device(
    x_device_key: str = Header(..., alias="X-Device-Key"),
    x_device_secret: str = Header(..., alias="X-Device-Secret"),
    db: Session = Depends(get_db),
) -> DeviceCredential:
    """Authenticate a bus-scoped simulator/device credential via headers."""
    cred = db.scalar(
        select(DeviceCredential).where(DeviceCredential.key_prefix == x_device_key)
    )
    if (
        cred is None
        or cred.is_revoked
        or not hmac.compare_digest(cred.secret_hash, hash_token(x_device_secret))
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or revoked device credentials",
        )
    cred.last_used_at = datetime.now(timezone.utc)
    return cred


@router.post(
    "/ingest",
    response_model=GpsIngestResponse,
    summary="Ingest authenticated GPS telemetry for an active trip",
)
def ingest_gps(
    payload: GpsIngestRequest,
    device: DeviceCredential = Depends(authenticate_device),
    db: Session = Depends(get_db),
) -> GpsIngestResponse:
    if device.bus_id != payload.bus_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Device credential is not scoped to this bus",
        )
    set_school_rls_context(db, device.school_id)
    try:
        return ingest_gps_observation(
            db,
            payload=payload,
            expected_school_id=device.school_id,
        )
    finally:
        clear_rls_context(db)
