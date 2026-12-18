import hmac
import uuid
from datetime import datetime, timezone

import jwt
from fastapi import Depends, HTTPException, Request, status
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.core.audit import record_access_log
from app.core.database import get_db
from app.core.security import decode_access_token, hash_token
from app.models import (
    ParentStudentLink,
    Student,
    StudentAssignment,
    Trip,
    User,
    UserRole,
    UserSession,
)

ACCESS_COOKIE_NAME = "ps10_access_token"
REFRESH_COOKIE_NAME = "ps10_refresh_token"
CSRF_COOKIE_NAME = "ps10_csrf_token"
CSRF_HEADER_NAME = "x-csrf-token"


def get_request_id(request: Request) -> str:
    """Return caller-provided X-Request-ID or generate a fresh UUID."""
    return request.headers.get("x-request-id") or str(uuid.uuid4())


def _apply_rls_context(db: Session, user: User) -> None:
    """Bind school, user, and role to the current DB transaction via SET LOCAL."""
    # SET LOCAL scopes settings to the current transaction, preventing pool leakage.
    db.execute(text("SELECT set_config('app.current_school_id', :sid, true)"), {"sid": str(user.school_id)})
    db.execute(text("SELECT set_config('app.current_user_id', :uid, true)"), {"uid": str(user.id)})
    db.execute(text("SELECT set_config('app.current_role', :role, true)"), {"role": user.role.value})


def get_current_user(
    request: Request,
    db: Session = Depends(get_db),
    request_id: str = Depends(get_request_id),
) -> User:
    """Authenticate user via HTTP-only JWT cookie and active server-side session."""
    token = request.cookies.get(ACCESS_COOKIE_NAME)
    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required",
        )

    try:
        payload = decode_access_token(token)
        user_id = uuid.UUID(payload["sub"])
        session_id = uuid.UUID(payload["sid"])
    except (jwt.PyJWTError, KeyError, ValueError):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired authentication token",
        )

    session = db.scalar(
        select(UserSession).where(
            UserSession.id == session_id,
            UserSession.user_id == user_id,
        )
    )
    now = datetime.now(timezone.utc)
    if session is None or session.revoked_at is not None or session.expires_at <= now:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session is invalid or revoked",
        )

    user = db.scalar(select(User).where(User.id == user_id))
    if user is None or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User account is inactive",
        )

    request.state.session_id = session.id
    request.state.request_id = request_id
    _apply_rls_context(db, user)
    return user


def verify_csrf(
    request: Request,
    db: Session = Depends(get_db),
) -> None:
    """Enforce double-submit CSRF cookie/header check and session CSRF hash."""
    cookie_csrf = request.cookies.get(CSRF_COOKIE_NAME)
    header_csrf = request.headers.get(CSRF_HEADER_NAME)

    if not cookie_csrf or not header_csrf or not hmac.compare_digest(cookie_csrf, header_csrf):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="CSRF validation failed",
        )

    session_id = getattr(request.state, "session_id", None)
    if session_id is not None:
        session = db.scalar(select(UserSession).where(UserSession.id == session_id))
        if session is None or not hmac.compare_digest(
            session.csrf_token_hash, hash_token(header_csrf)
        ):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="CSRF session mismatch",
            )


def require_admin(
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    request_id: str = Depends(get_request_id),
) -> User:
    """Allow access only to ADMIN users."""
    if current_user.role != UserRole.ADMIN:
        record_access_log(
            db,
            school_id=current_user.school_id,
            actor_user_id=current_user.id,
            action="ADMIN_ACCESS",
            resource_type="admin_endpoint",
            resource_id=request.url.path,
            request_id=request_id,
            outcome="DENIED",
        )
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Administrator role required",
        )
    return current_user


def require_parent(
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    request_id: str = Depends(get_request_id),
) -> User:
    """Allow access only to PARENT users."""
    if current_user.role != UserRole.PARENT:
        record_access_log(
            db,
            school_id=current_user.school_id,
            actor_user_id=current_user.id,
            action="PARENT_ACCESS",
            resource_type="parent_endpoint",
            resource_id=request.url.path,
            request_id=request_id,
            outcome="DENIED",
        )
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Parent role required",
        )
    return current_user


def get_authorised_student(
    student_id: uuid.UUID,
    current_user: User,
    db: Session,
    request_id: str,
) -> Student:
    """Verify parent-child link and school boundary for a student resource."""
    link = db.scalar(
        select(ParentStudentLink).where(
            ParentStudentLink.parent_user_id == current_user.id,
            ParentStudentLink.student_id == student_id,
            ParentStudentLink.school_id == current_user.school_id,
        )
    )
    if link is None:
        record_access_log(
            db,
            school_id=current_user.school_id,
            actor_user_id=current_user.id,
            action="READ_STUDENT",
            resource_type="student",
            resource_id=str(student_id),
            request_id=request_id,
            outcome="DENIED",
        )
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Not authorised to access this student",
        )

    student = db.scalar(
        select(Student).where(
            Student.id == student_id,
            Student.school_id == current_user.school_id,
        )
    )
    if student is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Student not found")
    return student


def get_authorised_trip(
    trip_id: uuid.UUID,
    current_user: User,
    db: Session,
    request_id: str,
) -> Trip:
    """Verify parent has an active child assignment on the requested trip's schedule."""
    trip = db.scalar(
        select(Trip).where(
            Trip.id == trip_id,
            Trip.school_id == current_user.school_id,
        )
    )
    if trip is None:
        record_access_log(
            db,
            school_id=current_user.school_id,
            actor_user_id=current_user.id,
            action="READ_TRIP",
            resource_type="trip",
            resource_id=str(trip_id),
            request_id=request_id,
            outcome="DENIED",
        )
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Not authorised to access this trip",
        )

    assignment = db.scalar(
        select(StudentAssignment)
        .join(
            ParentStudentLink,
            ParentStudentLink.student_id == StudentAssignment.student_id,
        )
        .where(
            ParentStudentLink.parent_user_id == current_user.id,
            StudentAssignment.schedule_id == trip.schedule_id,
            StudentAssignment.school_id == current_user.school_id,
            StudentAssignment.is_active.is_(True),
        )
    )
    if assignment is None:
        record_access_log(
            db,
            school_id=current_user.school_id,
            actor_user_id=current_user.id,
            action="READ_TRIP",
            resource_type="trip",
            resource_id=str(trip_id),
            request_id=request_id,
            outcome="DENIED",
        )
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Not authorised to access this trip",
        )
    return trip
