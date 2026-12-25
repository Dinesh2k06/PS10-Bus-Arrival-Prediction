import json
from functools import lru_cache
from typing import Annotated, Any

from pydantic import computed_field, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=True,
        extra="ignore",
    )

    PROJECT_NAME: str = "Parent Bus Arrival & Delay Prediction Portal"
    PROJECT_VERSION: str = "0.1.0"
    ENVIRONMENT: str = "development"
    API_V1_PREFIX: str = "/api/v1"
    LOG_LEVEL: str = "INFO"

    # CORS origins for browser-to-backend requests
    CORS_ORIGINS: Annotated[list[str], NoDecode] = [
        "http://localhost:3000",
        "http://127.0.0.1:3000",
    ]

    # PostgreSQL configuration (no hardcoded production credentials)
    POSTGRES_HOST: str = "postgres"
    POSTGRES_PORT: int = 5432
    POSTGRES_DB: str = "ps10_bus_portal"
    POSTGRES_USER: str = ""
    POSTGRES_PASSWORD: str = ""
    DATABASE_URL: str | None = None

    # Redis configuration
    REDIS_HOST: str = "redis"
    REDIS_PORT: int = 6379
    REDIS_DB: int = 0
    REDIS_URL: str | None = None

    # Authentication & Security
    JWT_SECRET_KEY: str = ""
    JWT_ALGORITHM: str = "HS256"
    JWT_ISSUER: str = "ps10-bus-portal"
    JWT_AUDIENCE: str = "ps10-bus-portal-users"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 15
    REFRESH_TOKEN_EXPIRE_DAYS: int = 7
    COOKIE_SECURE: bool = False
    COOKIE_SAMESITE: str = "lax"
    LOGIN_RATE_LIMIT_MAX_ATTEMPTS: int = 5
    LOGIN_RATE_LIMIT_WINDOW_SECONDS: int = 60

    # Synthetic Seed Passwords (dev/test only via env)
    SEED_ADMIN_PASSWORD: str = ""
    SEED_PARENT_PASSWORD: str = ""

    # GPS Validation & Freshness Thresholds (Day 3)
    GPS_MAX_SPEED_KMH: float = 110.0
    GPS_MAX_JUMP_SPEED_KMH: float = 140.0
    GPS_FUTURE_TOLERANCE_SECONDS: int = 30
    GPS_FRESHNESS_LIVE_SECONDS: int = 30
    GPS_FRESHNESS_STALE_SECONDS: int = 120
    GPS_FRESHNESS_OUTAGE_SECONDS: int = 600
    GPS_SIMULATION_INTERVAL_SECONDS: float = 10.0
    GPS_DEFAULT_DWELL_SECONDS: float = 45.0
    GPS_DWELL_MIN_SECONDS: float = 30.0
    GPS_DWELL_MAX_SECONDS: float = 120.0

    # Day 5: Arrival, Delay & ML Runtime Configuration
    GPS_ARRIVAL_GEOFENCE_METERS: float = 50.0
    GPS_ARRIVAL_MAX_SPEED_KMH: float = 5.0
    DELAY_THRESHOLD_SECONDS: int = 300
    ML_ARTIFACTS_DIR: str = "/app/artifacts/models_v2"
    ENABLE_EMBEDDED_WORKER: bool = False
    EMBEDDED_WORKER_INTERVAL_SECONDS: int = 10

    # E3.3: Intelligent Journey Notification Thresholds
    NOTIFICATION_GET_READY_MINUTES: int = 10
    NOTIFICATION_PROCEED_TO_STOP_MINUTES: int = 5
    NOTIFICATION_BUS_NEARBY_METRES: float = 500.0

    @model_validator(mode="after")
    def validate_notification_thresholds(self) -> "Settings":
        if self.NOTIFICATION_PROCEED_TO_STOP_MINUTES < 1:
            raise ValueError("NOTIFICATION_PROCEED_TO_STOP_MINUTES must be >= 1")
        if self.NOTIFICATION_GET_READY_MINUTES <= self.NOTIFICATION_PROCEED_TO_STOP_MINUTES:
            raise ValueError(
                "NOTIFICATION_GET_READY_MINUTES must be greater than NOTIFICATION_PROCEED_TO_STOP_MINUTES"
            )
        if self.NOTIFICATION_BUS_NEARBY_METRES <= 0.0:
            raise ValueError("NOTIFICATION_BUS_NEARBY_METRES must be > 0")
        return self

    @field_validator("CORS_ORIGINS", mode="before")
    @classmethod
    def parse_cors_origins(cls, value: Any) -> list[str]:
        if isinstance(value, str):
            stripped = value.strip()
            if stripped.startswith("["):
                return json.loads(stripped)
            return [origin.strip() for origin in stripped.split(",") if origin.strip()]
        return value

    @computed_field
    @property
    def sqlalchemy_database_uri(self) -> str:
        if self.DATABASE_URL:
            if self.DATABASE_URL.startswith("postgres://"):
                return "postgresql+psycopg2://" + self.DATABASE_URL[len("postgres://") :]
            if self.DATABASE_URL.startswith("postgresql://"):
                return "postgresql+psycopg2://" + self.DATABASE_URL[len("postgresql://") :]
            return self.DATABASE_URL
        if not self.POSTGRES_USER or not self.POSTGRES_PASSWORD:
            return ""
        return (
            f"postgresql+psycopg2://{self.POSTGRES_USER}:{self.POSTGRES_PASSWORD}"
            f"@{self.POSTGRES_HOST}:{self.POSTGRES_PORT}/{self.POSTGRES_DB}"
        )

    @computed_field
    @property
    def redis_connection_url(self) -> str:
        if self.REDIS_URL:
            return self.REDIS_URL
        return f"redis://{self.REDIS_HOST}:{self.REDIS_PORT}/{self.REDIS_DB}"


@lru_cache
def get_settings() -> Settings:
    """Return cached application settings instance."""
    return Settings()


settings = get_settings()
