from datetime import datetime, timedelta, timezone
import hmac

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import (
    ACCESS_COOKIE_NAME,
    CSRF_COOKIE_NAME,
    CSRF_HEADER_NAME,
    REFRESH_COOKIE_NAME,
    get_current_user,
    get_request_id,
    verify_csrf,
)
from app.core.audit import record_access_log
from app.core.config import settings
from app.core.database import get_db
from app.core.rate_limit import (
    clear_login_rate_limit,
    is_login_rate_limited,
    record_failed_login,
)
from app.core.security import (
    create_access_token,
    generate_opaque_token,
    hash_password,
    hash_token,
    verify_password,
)
from app.models import User, UserSession
from app.schemas.auth import (
    ActivateAccountRequest,
    AuthStatusResponse,
    LoginRequest,
    MessageResponse,
    UserProfileResponse,
)

router = APIRouter(prefix="/auth", tags=["auth"])


def _set_auth_cookies(
    response: Response,
    *,
    access_token: str,
    refresh_token: str,
    csrf_token: str,
) -> None:
    response.set_cookie(
        key=ACCESS_COOKIE_NAME,
        value=access_token,
        httponly=True,
        secure=settings.COOKIE_SECURE,
        samesite=settings.COOKIE_SAMESITE,
        max_age=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
        path="/",
    )
    response.set_cookie(
        key=REFRESH_COOKIE_NAME,
        value=refresh_token,
        httponly=True,
        secure=settings.COOKIE_SECURE,
        samesite=settings.COOKIE_SAMESITE,
        max_age=settings.REFRESH_TOKEN_EXPIRE_DAYS * 86400,
        path="/api/v1/auth",
    )
    response.set_cookie(
        key=CSRF_COOKIE_NAME,
        value=csrf_token,
        httponly=False,
        secure=settings.COOKIE_SECURE,
        samesite=settings.COOKIE_SAMESITE,
        max_age=settings.REFRESH_TOKEN_EXPIRE_DAYS * 86400,
        path="/",
    )


def _clear_auth_cookies(response: Response) -> None:
    response.delete_cookie(key=ACCESS_COOKIE_NAME, path="/")
    response.delete_cookie(key=REFRESH_COOKIE_NAME, path="/api/v1/auth")
    response.delete_cookie(key=CSRF_COOKIE_NAME, path="/")


@router.post(
    "/login",
    response_model=AuthStatusResponse,
    summary="Authenticate user and issue HTTP-only session cookies",
)
def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
    request_id: str = Depends(get_request_id),
) -> AuthStatusResponse:
    rate_key = payload.email.lower()
    if is_login_rate_limited(rate_key):
        record_access_log(
            db,
            school_id=None,
            actor_user_id=None,
            action="LOGIN",
            resource_type="auth",
            resource_id=None,
            request_id=request_id,
            outcome="RATE_LIMITED",
        )
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many login attempts. Please try again shortly.",
        )

    user = db.scalar(select(User).where(User.email == rate_key))
    if user is None or not user.is_active or not verify_password(payload.password, user.password_hash):
        record_failed_login(rate_key)
        record_access_log(
            db,
            school_id=user.school_id if user else None,
            actor_user_id=user.id if user else None,
            action="LOGIN",
            resource_type="auth",
            resource_id=None,
            request_id=request_id,
            outcome="FAILED",
        )
        db.commit()
        # Generic error: never reveal whether the account exists
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password",
        )

    clear_login_rate_limit(rate_key)

    refresh_token = generate_opaque_token(32)
    csrf_token = generate_opaque_token(24)
    now = datetime.now(timezone.utc)
    session = UserSession(
        user_id=user.id,
        refresh_token_hash=hash_token(refresh_token),
        csrf_token_hash=hash_token(csrf_token),
        expires_at=now + timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS),
        user_agent=(request.headers.get("user-agent") or "")[:255] or None,
    )
    db.add(session)
    db.flush()

    access_token = create_access_token(
        user_id=str(user.id),
        role=user.role.value,
        school_id=str(user.school_id),
        session_id=str(session.id),
    )
    record_access_log(
        db,
        school_id=user.school_id,
        actor_user_id=user.id,
        action="LOGIN",
        resource_type="session",
        resource_id=str(session.id),
        request_id=request_id,
        outcome="SUCCESS",
    )
    db.commit()

    _set_auth_cookies(
        response,
        access_token=access_token,
        refresh_token=refresh_token,
        csrf_token=csrf_token,
    )
    return AuthStatusResponse(
        user=UserProfileResponse.model_validate(user),
        csrf_token=csrf_token,
    )


@router.post(
    "/refresh",
    response_model=AuthStatusResponse,
    dependencies=[Depends(verify_csrf)],
    summary="Rotate refresh token and issue new access cookie",
)
def refresh_session(
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
    request_id: str = Depends(get_request_id),
) -> AuthStatusResponse:
    raw_refresh = request.cookies.get(REFRESH_COOKIE_NAME)
    if not raw_refresh:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Refresh token missing",
        )

    session = db.scalar(
        select(UserSession).where(UserSession.refresh_token_hash == hash_token(raw_refresh))
    )
    now = datetime.now(timezone.utc)
    if session is None or session.revoked_at is not None or session.expires_at <= now:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired refresh session",
        )

    header_csrf = request.headers.get(CSRF_HEADER_NAME) or ""
    if not hmac.compare_digest(session.csrf_token_hash, hash_token(header_csrf)):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="CSRF session mismatch",
        )

    user = db.scalar(select(User).where(User.id == session.user_id))
    if user is None or not user.is_active:
        session.revoked_at = now
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User account is inactive",
        )

    new_refresh = generate_opaque_token(32)
    new_csrf = generate_opaque_token(24)
    session.refresh_token_hash = hash_token(new_refresh)
    session.csrf_token_hash = hash_token(new_csrf)
    session.expires_at = now + timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS)

    access_token = create_access_token(
        user_id=str(user.id),
        role=user.role.value,
        school_id=str(user.school_id),
        session_id=str(session.id),
    )
    record_access_log(
        db,
        school_id=user.school_id,
        actor_user_id=user.id,
        action="REFRESH_SESSION",
        resource_type="session",
        resource_id=str(session.id),
        request_id=request_id,
        outcome="SUCCESS",
    )
    db.commit()

    _set_auth_cookies(
        response,
        access_token=access_token,
        refresh_token=new_refresh,
        csrf_token=new_csrf,
    )
    return AuthStatusResponse(
        user=UserProfileResponse.model_validate(user),
        csrf_token=new_csrf,
    )


@router.post(
    "/logout",
    response_model=MessageResponse,
    dependencies=[Depends(verify_csrf)],
    summary="Revoke current server-side session and clear cookies",
)
def logout(
    request: Request,
    response: Response,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    request_id: str = Depends(get_request_id),
) -> MessageResponse:
    session_id = getattr(request.state, "session_id", None)
    if session_id is not None:
        session = db.scalar(select(UserSession).where(UserSession.id == session_id))
        if session is not None and session.revoked_at is None:
            session.revoked_at = datetime.now(timezone.utc)

    record_access_log(
        db,
        school_id=current_user.school_id,
        actor_user_id=current_user.id,
        action="LOGOUT",
        resource_type="session",
        resource_id=str(session_id) if session_id else None,
        request_id=request_id,
        outcome="SUCCESS",
    )
    db.commit()
    _clear_auth_cookies(response)
    return MessageResponse(message="Logged out successfully")


@router.get(
    "/me",
    response_model=UserProfileResponse,
    summary="Return currently authenticated user profile",
)
def get_me(current_user: User = Depends(get_current_user)) -> UserProfileResponse:
    return UserProfileResponse.model_validate(current_user)


@router.post(
    "/activate",
    response_model=MessageResponse,
    summary="Activate an admin-created user account with a single-use token",
)
def activate_account(
    payload: ActivateAccountRequest,
    db: Session = Depends(get_db),
    request_id: str = Depends(get_request_id),
) -> MessageResponse:
    token_digest = hash_token(payload.token)
    now = datetime.now(timezone.utc)
    user = db.scalar(select(User).where(User.activation_token_hash == token_digest))

    if (
        user is None
        or user.activation_expires_at is None
        or user.activation_expires_at <= now
    ):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid or expired activation token",
        )

    user.password_hash = hash_password(payload.new_password)
    user.is_active = True
    user.activated_at = now
    user.activation_token_hash = None
    user.activation_expires_at = None

    record_access_log(
        db,
        school_id=user.school_id,
        actor_user_id=user.id,
        action="ACTIVATE_ACCOUNT",
        resource_type="user",
        resource_id=str(user.id),
        request_id=request_id,
        outcome="SUCCESS",
    )
    db.commit()
    return MessageResponse(message="Account activated successfully")
