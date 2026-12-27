"""PostgreSQL Row-Level Security (RLS) transaction-local context helpers."""

import uuid

from sqlalchemy import event, text
from sqlalchemy.orm import Session

RLS_INFO_KEY = "rls_context"


def _apply_local_rls(target, ctx: dict[str, str]) -> None:
    """Apply transaction-local (SET LOCAL) RLS GUCs onto a Session or Connection."""
    target.execute(
        text(
            "SELECT "
            "set_config('app.current_school_id', :sid, true), "
            "set_config('app.current_user_id', :uid, true), "
            "set_config('app.current_role', :role, true)"
        ),
        {
            "sid": ctx.get("school_id", ""),
            "uid": ctx.get("user_id", ""),
            "role": ctx.get("role", ""),
        },
    )


@event.listens_for(Session, "after_begin")
def _on_session_after_begin(session: Session, transaction, connection) -> None:
    """Reapply transaction-local RLS GUCs whenever a Session starts a new transaction.

    Because SET LOCAL (is_local=true) is automatically wiped by PostgreSQL on COMMIT
    and ROLLBACK, physical connections returned to the pool never retain stale RLS state,
    while multi-transaction requests (e.g. db.commit() followed by db.refresh())
    retain their intended RLS context automatically.
    """
    ctx = session.info.get(RLS_INFO_KEY)
    if ctx:
        _apply_local_rls(connection, ctx)


def set_rls_context(
    db: Session,
    *,
    school_id: uuid.UUID,
    user_id: uuid.UUID | None = None,
    role: str = "ADMIN",
) -> None:
    """Bind transaction-local RLS variables to the Session and its active transaction."""
    ctx = {
        "school_id": str(school_id),
        "user_id": str(user_id) if user_id is not None else "",
        "role": role,
    }
    db.info[RLS_INFO_KEY] = ctx
    if db.in_transaction():
        _apply_local_rls(db, ctx)


def set_school_rls_context(
    db: Session, school_id: uuid.UUID, *, role: str = "ADMIN"
) -> None:
    """Bind transaction-local RLS variables for trusted background/device operations."""
    set_rls_context(db, school_id=school_id, user_id=None, role=role)


def clear_rls_context(db: Session) -> None:
    """Clear stored RLS context from the Session and reset active transaction GUCs."""
    db.info.pop(RLS_INFO_KEY, None)
    if db.in_transaction():
        try:
            _apply_local_rls(db, {"school_id": "", "user_id": "", "role": ""})
        except Exception:
            # If the current transaction is already aborted/failed, PostgreSQL will
            # wipe all transaction-local (SET LOCAL) GUCs on rollback/close.
            pass
