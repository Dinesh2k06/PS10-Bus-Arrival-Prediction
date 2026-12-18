import uuid

from fastapi import APIRouter, Depends, status
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.api.deps import (
    get_authorised_student,
    get_authorised_trip,
    get_request_id,
    require_parent,
    verify_csrf,
)
from app.core.audit import record_access_log
from app.core.database import get_db
from app.models import (
    DeletionRequest,
    ParentStudentLink,
    Schedule,
    StudentAssignment,
    Trip,
    TripStatus,
    User,
)
from app.schemas.portal import (
    ActiveTripOut,
    DeletionRequestCreate,
    DeletionRequestOut,
    ParentAssignmentOut,
    ParentChildOut,
)

router = APIRouter(prefix="/parent", tags=["parent"])


@router.get("/children", response_model=list[ParentChildOut], summary="List authorised children")
def list_children(
    current_user: User = Depends(require_parent),
    db: Session = Depends(get_db),
) -> list[ParentChildOut]:
    links = db.scalars(
        select(ParentStudentLink)
        .where(
            ParentStudentLink.parent_user_id == current_user.id,
            ParentStudentLink.school_id == current_user.school_id,
        )
        .options(joinedload(ParentStudentLink.student))
    ).all()
    return [
        ParentChildOut(
            id=link.student.id,
            student_code=link.student.student_code,
            display_name=link.student.display_name,
            grade_label=link.student.grade_label,
            relationship_type=link.relationship_type,
        )
        for link in links
    ]


@router.get(
    "/children/{student_id}",
    response_model=ParentChildOut,
    summary="Get details for one authorised child",
)
def get_child_detail(
    student_id: uuid.UUID,
    current_user: User = Depends(require_parent),
    db: Session = Depends(get_db),
    request_id: str = Depends(get_request_id),
) -> ParentChildOut:
    student = get_authorised_student(student_id, current_user, db, request_id)
    link = db.scalar(
        select(ParentStudentLink).where(
            ParentStudentLink.parent_user_id == current_user.id,
            ParentStudentLink.student_id == student.id,
        )
    )
    return ParentChildOut(
        id=student.id,
        student_code=student.student_code,
        display_name=student.display_name,
        grade_label=student.grade_label,
        relationship_type=link.relationship_type if link else "GUARDIAN",
    )


@router.get(
    "/assignments",
    response_model=list[ParentAssignmentOut],
    summary="List transport assignments for authorised children",
)
def list_parent_assignments(
    current_user: User = Depends(require_parent),
    db: Session = Depends(get_db),
) -> list[ParentAssignmentOut]:
    rows = (
        db.scalars(
            select(StudentAssignment)
            .join(
                ParentStudentLink,
                ParentStudentLink.student_id == StudentAssignment.student_id,
            )
            .where(
                ParentStudentLink.parent_user_id == current_user.id,
                StudentAssignment.school_id == current_user.school_id,
                StudentAssignment.is_active.is_(True),
            )
            .options(
                joinedload(StudentAssignment.student),
                joinedload(StudentAssignment.schedule).joinedload(Schedule.bus),
                joinedload(StudentAssignment.schedule).joinedload(Schedule.route),
                joinedload(StudentAssignment.schedule).joinedload(Schedule.schedule_stops),
                joinedload(StudentAssignment.stop),
            )
        )
        .unique()
        .all()
    )

    result: list[ParentAssignmentOut] = []
    for row in rows:
        planned = next(
            (
                ss.planned_arrival_time
                for ss in row.schedule.schedule_stops
                if ss.stop_id == row.stop_id
            ),
            None,
        )
        result.append(
            ParentAssignmentOut(
                assignment_id=row.id,
                student_id=row.student_id,
                student_name=row.student.display_name,
                schedule_id=row.schedule_id,
                schedule_code=row.schedule.schedule_code,
                shift=row.schedule.shift,
                departure_time=row.schedule.departure_time,
                bus_code=row.schedule.bus.bus_code,
                route_code=row.schedule.route.route_code,
                route_name=row.schedule.route.name,
                stop_code=row.stop.stop_code,
                stop_name=row.stop.name,
                planned_arrival_time=planned,
            )
        )
    return result


@router.get(
    "/trips/active",
    response_model=list[ActiveTripOut],
    summary="List active trips authorised for the parent's children",
)
def list_active_trips(
    current_user: User = Depends(require_parent),
    db: Session = Depends(get_db),
) -> list[ActiveTripOut]:
    trips = (
        db.scalars(
            select(Trip)
            .join(StudentAssignment, StudentAssignment.schedule_id == Trip.schedule_id)
            .join(
                ParentStudentLink,
                ParentStudentLink.student_id == StudentAssignment.student_id,
            )
            .where(
                ParentStudentLink.parent_user_id == current_user.id,
                Trip.school_id == current_user.school_id,
                Trip.status == TripStatus.ACTIVE,
                StudentAssignment.is_active.is_(True),
            )
        )
        .unique()
        .all()
    )
    return [ActiveTripOut.model_validate(t) for t in trips]


@router.get(
    "/trips/{trip_id}",
    response_model=ActiveTripOut,
    summary="Get one authorised trip",
)
def get_trip_detail(
    trip_id: uuid.UUID,
    current_user: User = Depends(require_parent),
    db: Session = Depends(get_db),
    request_id: str = Depends(get_request_id),
) -> ActiveTripOut:
    trip = get_authorised_trip(trip_id, current_user, db, request_id)
    return ActiveTripOut.model_validate(trip)


@router.post(
    "/deletion-requests",
    response_model=DeletionRequestOut,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(verify_csrf)],
    summary="Submit a personal data deletion request",
)
def create_deletion_request(
    payload: DeletionRequestCreate,
    current_user: User = Depends(require_parent),
    db: Session = Depends(get_db),
    request_id: str = Depends(get_request_id),
) -> DeletionRequestOut:
    req = DeletionRequest(
        school_id=current_user.school_id,
        parent_user_id=current_user.id,
        reason=payload.reason,
    )
    db.add(req)
    db.flush()

    record_access_log(
        db,
        school_id=current_user.school_id,
        actor_user_id=current_user.id,
        action="CREATE_DELETION_REQUEST",
        resource_type="deletion_request",
        resource_id=str(req.id),
        request_id=request_id,
        outcome="SUCCESS",
    )
    db.commit()
    db.refresh(req)
    return DeletionRequestOut.model_validate(req)


@router.get(
    "/deletion-requests",
    response_model=list[DeletionRequestOut],
    summary="List own deletion requests",
)
def list_own_deletion_requests(
    current_user: User = Depends(require_parent),
    db: Session = Depends(get_db),
) -> list[DeletionRequestOut]:
    rows = db.scalars(
        select(DeletionRequest)
        .where(
            DeletionRequest.school_id == current_user.school_id,
            DeletionRequest.parent_user_id == current_user.id,
        )
        .order_by(DeletionRequest.created_at.desc())
    ).all()
    return [DeletionRequestOut.model_validate(r) for r in rows]
