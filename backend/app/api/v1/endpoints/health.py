from fastapi import APIRouter, Response, status

from app.core.config import settings
from app.core.database import check_postgres_connection
from app.core.redis_client import check_redis_connection
from app.ml.runtime_service import runtime_ml_service
from app.schemas.health import (
    DependencyStatus,
    HealthResponse,
    ReadinessChecks,
    ReadinessResponse,
)

router = APIRouter(tags=["health"])


@router.get(
    "/health",
    response_model=HealthResponse,
    summary="Liveness health check",
    description="Reports whether the FastAPI backend process is running.",
)
def get_health() -> HealthResponse:
    return HealthResponse(
        status="ok",
        service=settings.PROJECT_NAME,
        version=settings.PROJECT_VERSION,
        environment=settings.ENVIRONMENT,
    )


@router.get(
    "/health/ready",
    response_model=ReadinessResponse,
    summary="Readiness check",
    description="Verifies live connectivity to PostgreSQL and Redis.",
)
def get_readiness(response: Response) -> ReadinessResponse:
    pg_ok, pg_detail = check_postgres_connection()
    redis_ok, redis_detail = check_redis_connection()

    all_ready = pg_ok and redis_ok
    if not all_ready:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE

    return ReadinessResponse(
        status="ready" if all_ready else "degraded",
        service=settings.PROJECT_NAME,
        version=settings.PROJECT_VERSION,
        checks=ReadinessChecks(
            postgres=DependencyStatus(
                status="up" if pg_ok else "down",
                detail="ok" if pg_ok else pg_detail,
            ),
            redis=DependencyStatus(
                status="up" if redis_ok else "down",
                detail="ok" if redis_ok else redis_detail,
            ),
            ml_model=DependencyStatus(
                status="up" if runtime_ml_service.is_ready else "fallback",
                detail=runtime_ml_service.model_version
                or runtime_ml_service.load_error
                or "historical_baseline_fallback",
            ),
        ),
    )
