import uuid

from sqlalchemy.orm import Session

from app.models import AccessLog


def record_access_log(
    db: Session,
    *,
    school_id: uuid.UUID | None,
    actor_user_id: uuid.UUID | None,
    action: str,
    resource_type: str,
    resource_id: str | None,
    request_id: str,
    outcome: str,
) -> None:
    """Persist an audit log entry without storing credentials, tokens, or PII."""
    entry = AccessLog(
        school_id=school_id,
        actor_user_id=actor_user_id,
        action=action,
        resource_type=resource_type,
        resource_id=resource_id,
        request_id=request_id,
        outcome=outcome,
    )
    db.add(entry)
    db.flush()
