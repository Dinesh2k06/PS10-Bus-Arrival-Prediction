from pydantic import BaseModel


class DependencyStatus(BaseModel):
    status: str
    detail: str


class HealthResponse(BaseModel):
    status: str
    service: str
    version: str
    environment: str


class ReadinessChecks(BaseModel):
    postgres: DependencyStatus
    redis: DependencyStatus
    ml_model: DependencyStatus | None = None


class ReadinessResponse(BaseModel):
    status: str
    service: str
    version: str
    checks: ReadinessChecks
