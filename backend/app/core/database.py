from collections.abc import Generator
import logging

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.core.config import settings

logger = logging.getLogger(__name__)


class Base(DeclarativeBase):
    """Base class for all SQLAlchemy ORM models."""


def _build_engine() -> Engine | None:
    uri = settings.sqlalchemy_database_uri
    if not uri:
        return None
    return create_engine(
        uri,
        pool_pre_ping=True,
        pool_size=5,
        max_overflow=10,
        connect_args={"connect_timeout": 3},
    )


engine: Engine | None = _build_engine()
SessionLocal = (
    sessionmaker(autocommit=False, autoflush=False, bind=engine)
    if engine is not None
    else None
)


def get_db() -> Generator[Session, None, None]:
    """Yield a database session per request and clear RLS context before pooling."""
    if SessionLocal is None:
        raise RuntimeError("Database is not configured. Set DATABASE_URL or POSTGRES_* variables.")
    from app.core.rls import clear_rls_context

    db = SessionLocal()
    try:
        yield db
    finally:
        clear_rls_context(db)
        db.close()


def check_postgres_connection() -> tuple[bool, str]:
    """Execute a lightweight query to verify PostgreSQL connectivity."""
    if engine is None:
        return False, "Database credentials are not configured"
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
        return True, "connected"
    except Exception as exc:
        logger.warning("PostgreSQL readiness check failed: %s", exc)
        return False, str(exc)
