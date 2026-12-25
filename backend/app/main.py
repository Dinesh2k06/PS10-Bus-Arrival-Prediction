import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1.router import api_router
from app.core.config import settings
from app.core.database import SessionLocal
from app.core.exceptions import register_exception_handlers
from app.core.logging import configure_logging
from app.ml.runtime_service import runtime_ml_service
from app.simulator.runner import sim_runner
from app.workers.embedded import embedded_worker

configure_logging()
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    logger.info("Starting %s (%s)", settings.PROJECT_NAME, settings.ENVIRONMENT)
    if runtime_ml_service.initialize() and SessionLocal is not None:
        try:
            with SessionLocal() as db:
                runtime_ml_service.activate_registered_version(db)
        except Exception as exc:
            logger.warning("Could not activate model version in DB: %s", exc)
    sim_runner.start()
    embedded_worker.start()
    yield
    await embedded_worker.stop()
    await sim_runner.stop()
    logger.info("Shutting down %s", settings.PROJECT_NAME)


def create_application() -> FastAPI:
    docs_enabled = settings.ENVIRONMENT != "production"

    app = FastAPI(
        title=settings.PROJECT_NAME,
        version=settings.PROJECT_VERSION,
        docs_url="/docs" if docs_enabled else None,
        redoc_url="/redoc" if docs_enabled else None,
        openapi_url="/openapi.json" if docs_enabled else None,
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.CORS_ORIGINS,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["*"],
    )

    register_exception_handlers(app)
    app.include_router(api_router, prefix=settings.API_V1_PREFIX)
    return app


app = create_application()
