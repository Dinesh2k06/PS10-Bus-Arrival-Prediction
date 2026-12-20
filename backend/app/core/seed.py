"""Reproducible, idempotent synthetic development data seeder for PS10 Day 2.

Usage:
    python -m app.core.seed
"""

from datetime import time
import logging

from faker import Faker
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import SessionLocal
from app.core.security import generate_opaque_token, hash_password, hash_token
from app.ml.feature_contract import project_gps_onto_route
from app.models import (
    Bus,
    DeviceCredential,
    ParentStudentLink,
    Route,
    RouteDirection,
    RouteGeometry,
    RouteLandmark,
    RouteStop,
    Schedule,
    ScheduleStop,
    School,
    ShiftType,
    Stop,
    Student,
    StudentAssignment,
    User,
    UserRole,
)

logger = logging.getLogger(__name__)

# Fixed seed for reproducible synthetic Coimbatore-area data
SEED_VALUE = 42
DEPOT_COORD = (11.0285, 76.9515)

# Plausible synthetic Coimbatore-area route corridors (not verified real road routes)
SYNTHETIC_ROUTES = [
    {
        "code": "RT-01",
        "name": "North Gandhipuram Corridor (Synthetic)",
        "stops": [
            ("STP-01-1", "Synthetic Stop 1A - Thudiyalur", 11.0785, 76.9412),
            ("STP-01-2", "Synthetic Stop 1B - Kavundampalayam", 11.0542, 76.9465),
            ("STP-01-3", "Synthetic Stop 1C - Saibaba Colony", 11.0308, 76.9489),
            ("STP-01-4", "Synthetic Stop 1D - Gandhipuram", 11.0183, 76.9674),
            ("STP-01-5", "Synthetic Stop 1E - Race Course", 11.0014, 76.9736),
        ],
    },
    {
        "code": "RT-02",
        "name": "East Peelamedu Corridor (Synthetic)",
        "stops": [
            ("STP-02-1", "Synthetic Stop 2A - Neelambur", 11.0694, 77.0812),
            ("STP-02-2", "Synthetic Stop 2B - Chinniyampalayam", 11.0521, 77.0491),
            ("STP-02-3", "Synthetic Stop 2C - Sitra", 11.0419, 77.0268),
            ("STP-02-4", "Synthetic Stop 2D - Peelamedu", 11.0286, 77.0031),
            ("STP-02-5", "Synthetic Stop 2E - Lakshmi Mills", 11.0149, 76.9822),
        ],
    },
    {
        "code": "RT-03",
        "name": "West RS Puram Corridor (Synthetic)",
        "stops": [
            ("STP-03-1", "Synthetic Stop 3A - Vadavalli", 11.0246, 76.9015),
            ("STP-03-2", "Synthetic Stop 3B - PN Pudur", 11.0211, 76.9214),
            ("STP-03-3", "Synthetic Stop 3C - Lawley Road", 11.0155, 76.9382),
            ("STP-03-4", "Synthetic Stop 3D - RS Puram", 11.0082, 76.9511),
            ("STP-03-5", "Synthetic Stop 3E - Town Hall", 10.9971, 76.9619),
        ],
    },
    {
        "code": "RT-04",
        "name": "South Singanallur Corridor (Synthetic)",
        "stops": [
            ("STP-04-1", "Synthetic Stop 4A - Ondipudur", 10.9935, 77.0581),
            ("STP-04-2", "Synthetic Stop 4B - Singanallur", 10.9988, 77.0274),
            ("STP-04-3", "Synthetic Stop 4C - Ramanathapuram", 11.0019, 76.9982),
            ("STP-04-4", "Synthetic Stop 4D - Sungam", 10.9964, 76.9795),
            ("STP-04-5", "Synthetic Stop 4E - Red Fields", 11.0042, 76.9711),
        ],
    },
    {
        "code": "RT-05",
        "name": "South-West Ukkadam Corridor (Synthetic)",
        "stops": [
            ("STP-05-1", "Synthetic Stop 5A - Kuniyamuthur", 10.9632, 76.9428),
            ("STP-05-2", "Synthetic Stop 5B - Kovaipudur", 10.9519, 76.9261),
            ("STP-05-3", "Synthetic Stop 5C - Sundarapuram", 10.9714, 76.9692),
            ("STP-05-4", "Synthetic Stop 5D - Ukkadam", 10.9889, 76.9612),
            ("STP-05-5", "Synthetic Stop 5E - Oppanakara", 10.9958, 76.9601),
        ],
    },
]


def seed_database(db: Session) -> dict[str, int]:
    """Seed synthetic school, users, buses, routes, stops, schedules, and assignments."""
    if not settings.SEED_ADMIN_PASSWORD or not settings.SEED_PARENT_PASSWORD:
        raise RuntimeError(
            "SEED_ADMIN_PASSWORD and SEED_PARENT_PASSWORD must be set in environment."
        )

    faker = Faker("en_IN")
    faker.seed_instance(SEED_VALUE)

    # 1. Fictional School
    school = db.scalar(select(School).where(School.code == "COIMBATORE-SYNTH-01"))
    if school is None:
        school = School(
            code="COIMBATORE-SYNTH-01",
            name="Coimbatore Synthetic Academy",
            latitude=11.0168,
            longitude=76.9558,
            timezone="Asia/Kolkata",
        )
        db.add(school)
        db.flush()

    # 2. Fictional School Destination Stop & Central Bus Depot Origin
    school_stop = db.scalar(
        select(Stop).where(Stop.school_id == school.id, Stop.stop_code == "STP-SCHOOL")
    )
    if school_stop is None:
        school_stop = Stop(
            school_id=school.id,
            stop_code="STP-SCHOOL",
            name="Coimbatore Synthetic Academy Campus",
            latitude=school.latitude,
            longitude=school.longitude,
            is_school_stop=True,
        )
        db.add(school_stop)
        db.flush()

    depot_stop = db.scalar(
        select(Stop).where(Stop.school_id == school.id, Stop.stop_code == "STP-DEPOT")
    )
    if depot_stop is None:
        depot_stop = Stop(
            school_id=school.id,
            stop_code="STP-DEPOT",
            name="Coimbatore Central Bus Depot (Synthetic Origin)",
            latitude=DEPOT_COORD[0],
            longitude=DEPOT_COORD[1],
            is_school_stop=False,
        )
        db.add(depot_stop)
        db.flush()

    # 3. Synthetic Users (1 Admin + 3 Parents)
    admin_user = db.scalar(select(User).where(User.email == "admin@ps10-demo.example"))
    if admin_user is None:
        admin_user = User(
            school_id=school.id,
            email="admin@ps10-demo.example",
            password_hash=hash_password(settings.SEED_ADMIN_PASSWORD),
            role=UserRole.ADMIN,
            full_name="Synthetic Transport Admin",
            is_active=True,
        )
        db.add(admin_user)

    parent_specs = [
        ("parent1@ps10-demo.example", "Parent One (Multi-Child)"),
        ("parent2@ps10-demo.example", "Parent Two (Single-Child)"),
        ("parent3@ps10-demo.example", "Parent Three (Single-Child)"),
    ]
    parents: list[User] = []
    for email, label in parent_specs:
        user = db.scalar(select(User).where(User.email == email))
        if user is None:
            user = User(
                school_id=school.id,
                email=email,
                password_hash=hash_password(settings.SEED_PARENT_PASSWORD),
                role=UserRole.PARENT,
                full_name=label,
                is_active=True,
            )
            db.add(user)
        parents.append(user)
    db.flush()

    # 4. Synthetic Students (4 students; parent1 gets 2 children, parent2 & parent3 get 1 each)
    student_specs = [
        ("STU-001", f"Synthetic Student {faker.first_name()}", "Grade 4", parents[0]),
        ("STU-002", f"Synthetic Student {faker.first_name()}", "Grade 7", parents[0]),
        ("STU-003", f"Synthetic Student {faker.first_name()}", "Grade 5", parents[1]),
        ("STU-004", f"Synthetic Student {faker.first_name()}", "Grade 8", parents[2]),
    ]
    students: list[Student] = []
    for code, display_name, grade, parent_user in student_specs:
        student = db.scalar(
            select(Student).where(Student.school_id == school.id, Student.student_code == code)
        )
        if student is None:
            student = Student(
                school_id=school.id,
                student_code=code,
                display_name=display_name,
                grade_label=grade,
            )
            db.add(student)
            db.flush()

        link = db.scalar(
            select(ParentStudentLink).where(
                ParentStudentLink.parent_user_id == parent_user.id,
                ParentStudentLink.student_id == student.id,
            )
        )
        if link is None:
            db.add(
                ParentStudentLink(
                    school_id=school.id,
                    parent_user_id=parent_user.id,
                    student_id=student.id,
                    relationship_type="GUARDIAN",
                )
            )
        students.append(student)
    db.flush()

    # 5. Five Simulated Buses + Bus-Scoped Device Credentials
    buses: list[Bus] = []
    for idx in range(1, 6):
        bus_code = f"BUS-0{idx}"
        bus = db.scalar(
            select(Bus).where(Bus.school_id == school.id, Bus.bus_code == bus_code)
        )
        if bus is None:
            bus = Bus(
                school_id=school.id,
                bus_code=bus_code,
                registration_no=f"TN-38-SYN-{1000 + idx}",
                capacity=40,
            )
            db.add(bus)
            db.flush()

        cred_prefix = f"dev_bus0{idx}"
        cred = db.scalar(
            select(DeviceCredential).where(DeviceCredential.key_prefix == cred_prefix)
        )
        if cred is None:
            db.add(
                DeviceCredential(
                    school_id=school.id,
                    bus_id=bus.id,
                    key_prefix=cred_prefix,
                    secret_hash=hash_token(generate_opaque_token(24)),
                    label=f"Simulator Credential for {bus_code}",
                )
            )
        buses.append(bus)
    db.flush()

    # 6. Five Predefined Routes, 5 Pickup Stops/Route, Geometry, and Morning + Evening Schedules
    morning_schedules: list[Schedule] = []
    evening_schedules: list[Schedule] = []
    first_stops: list[Stop] = []

    for idx, route_def in enumerate(SYNTHETIC_ROUTES):
        route = db.scalar(
            select(Route).where(
                Route.school_id == school.id, Route.route_code == route_def["code"]
            )
        )
        if route is None:
            route = Route(
                school_id=school.id,
                route_code=route_def["code"],
                name=route_def["name"],
                direction=RouteDirection.MORNING_PICKUP,
            )
            db.add(route)
            db.flush()

        from app.services.geo import haversine_km

        waypoints = (
            [DEPOT_COORD]
            + [(s[2], s[3]) for s in route_def["stops"]]
            + [(school_stop.latitude, school_stop.longitude)]
        )
        cum_m = [0.0]
        for i in range(len(waypoints) - 1):
            cum_m.append(
                cum_m[-1]
                + haversine_km(
                    waypoints[i][0],
                    waypoints[i][1],
                    waypoints[i + 1][0],
                    waypoints[i + 1][1],
                )
                * 1000.0
            )

        route_stops_list: list[Stop] = []
        for seq, (stop_code, stop_name, lat, lon) in enumerate(route_def["stops"], start=1):
            stop = db.scalar(
                select(Stop).where(Stop.school_id == school.id, Stop.stop_code == stop_code)
            )
            if stop is None:
                stop = Stop(
                    school_id=school.id,
                    stop_code=stop_code,
                    name=stop_name,
                    latitude=lat,
                    longitude=lon,
                    is_school_stop=False,
                )
                db.add(stop)
                db.flush()
            route_stops_list.append(stop)

            dist_km = round(cum_m[seq] / 1000.0, 2)
            rs = db.scalar(
                select(RouteStop).where(
                    RouteStop.route_id == route.id, RouteStop.stop_sequence == seq
                )
            )
            if rs is None:
                db.add(
                    RouteStop(
                        route_id=route.id,
                        stop_id=stop.id,
                        stop_sequence=seq,
                        distance_from_start_km=dist_km,
                    )
                )
            else:
                rs.distance_from_start_km = dist_km

        # Idempotently sync 7-point V2 RouteGeometry: [Depot, Stop1..5, School]
        for pt_seq, (pt_lat, pt_lon) in enumerate(waypoints):
            geom = db.scalar(
                select(RouteGeometry).where(
                    RouteGeometry.route_id == route.id,
                    RouteGeometry.point_sequence == pt_seq,
                )
            )
            if geom is None:
                db.add(
                    RouteGeometry(
                        route_id=route.id,
                        point_sequence=pt_seq,
                        latitude=pt_lat,
                        longitude=pt_lon,
                    )
                )
            else:
                geom.latitude = pt_lat
                geom.longitude = pt_lon

        first_stops.append(route_stops_list[0])
        bus = buses[idx]

        # Morning Pickup Schedule (Departs Depot at 07:05 IST -> Stop1..5 -> School at 07:50 IST)
        am_code = f"SCH-AM-0{idx + 1}"
        am_sched = db.scalar(
            select(Schedule).where(
                Schedule.school_id == school.id, Schedule.schedule_code == am_code
            )
        )
        if am_sched is None:
            am_sched = Schedule(
                school_id=school.id,
                bus_id=bus.id,
                route_id=route.id,
                schedule_code=am_code,
                shift=ShiftType.MORNING,
                departure_time=time(7, 5),
            )
            db.add(am_sched)
            db.flush()
            for seq, stop in enumerate(route_stops_list, start=1):
                db.add(
                    ScheduleStop(
                        schedule_id=am_sched.id,
                        stop_id=stop.id,
                        stop_sequence=seq,
                        planned_arrival_time=time(7, 15 + (seq - 1) * 7),
                    )
                )
            db.add(
                ScheduleStop(
                    schedule_id=am_sched.id,
                    stop_id=school_stop.id,
                    stop_sequence=len(route_stops_list) + 1,
                    planned_arrival_time=time(7, 50),
                )
            )
        else:
            am_sched.departure_time = time(7, 5)
            school_ss = db.scalar(
                select(ScheduleStop).where(
                    ScheduleStop.schedule_id == am_sched.id,
                    ScheduleStop.stop_id == school_stop.id,
                )
            )
            if school_ss is None:
                db.add(
                    ScheduleStop(
                        schedule_id=am_sched.id,
                        stop_id=school_stop.id,
                        stop_sequence=len(route_stops_list) + 1,
                        planned_arrival_time=time(7, 50),
                    )
                )
        morning_schedules.append(am_sched)

        # Evening Drop-off Schedule
        pm_code = f"SCH-PM-0{idx + 1}"
        pm_sched = db.scalar(
            select(Schedule).where(
                Schedule.school_id == school.id, Schedule.schedule_code == pm_code
            )
        )
        if pm_sched is None:
            pm_sched = Schedule(
                school_id=school.id,
                bus_id=bus.id,
                route_id=route.id,
                schedule_code=pm_code,
                shift=ShiftType.EVENING,
                departure_time=time(15, 30),
            )
            db.add(pm_sched)
            db.flush()
            for seq, stop in enumerate(reversed(route_stops_list), start=1):
                total_minutes = 15 * 60 + 30 + seq * 7
                db.add(
                    ScheduleStop(
                        schedule_id=pm_sched.id,
                        stop_id=stop.id,
                        stop_sequence=seq,
                        planned_arrival_time=time(total_minutes // 60, total_minutes % 60),
                    )
                )
        evening_schedules.append(pm_sched)

        # Synthetic Demonstration Landmarks (projected onto 7-point V2 RouteGeometry)
        landmark_specs = [
            (
                1,
                f"{route_def['code']} Junction (Synthetic Landmark)",
                "JUNCTION",
                (waypoints[2][0] + waypoints[3][0]) / 2.0,
                (waypoints[2][1] + waypoints[3][1]) / 2.0,
            ),
            (
                2,
                f"{route_def['code']} Transit Point (Synthetic Landmark)",
                "BUS_STAND",
                (waypoints[4][0] + waypoints[5][0]) / 2.0,
                (waypoints[4][1] + waypoints[5][1]) / 2.0,
            ),
        ]
        for disp_order, lm_name, lm_type, lm_lat, lm_lon in landmark_specs:
            _, dist_m, _ = project_gps_onto_route(lm_lat, lm_lon, waypoints, cum_m)
            existing_lm = db.scalar(
                select(RouteLandmark).where(
                    RouteLandmark.route_id == route.id,
                    RouteLandmark.direction == "BOTH",
                    RouteLandmark.display_order == disp_order,
                )
            )
            if existing_lm is None:
                db.add(
                    RouteLandmark(
                        school_id=school.id,
                        route_id=route.id,
                        direction="BOTH",
                        name=lm_name,
                        landmark_type=lm_type,
                        latitude=round(lm_lat, 6),
                        longitude=round(lm_lon, 6),
                        distance_along_route_m=round(dist_m, 2),
                        display_order=disp_order,
                        is_active=True,
                    )
                )
            else:
                existing_lm.distance_along_route_m = round(dist_m, 2)

    db.flush()

    # 7. Student-to-Bus and Stop Assignments (Morning & Evening)
    assignment_map = [
        (students[0], morning_schedules[0], evening_schedules[0], first_stops[0]),
        (students[1], morning_schedules[1], evening_schedules[1], first_stops[1]),
        (students[2], morning_schedules[2], evening_schedules[2], first_stops[2]),
        (students[3], morning_schedules[3], evening_schedules[3], first_stops[3]),
    ]
    for student, am_sched, pm_sched, stop in assignment_map:
        for sched in (am_sched, pm_sched):
            exists = db.scalar(
                select(StudentAssignment).where(
                    StudentAssignment.student_id == student.id,
                    StudentAssignment.schedule_id == sched.id,
                )
            )
            if exists is None:
                db.add(
                    StudentAssignment(
                        school_id=school.id,
                        student_id=student.id,
                        schedule_id=sched.id,
                        stop_id=stop.id,
                    )
                )

    db.commit()

    return {
        "schools": 1,
        "admins": 1,
        "parents": len(parents),
        "students": len(students),
        "buses": len(buses),
        "routes": len(SYNTHETIC_ROUTES),
        "pickup_stops": len(SYNTHETIC_ROUTES) * 5,
        "school_stops": 1,
        "schedules": len(morning_schedules) + len(evening_schedules),
        "landmarks": len(SYNTHETIC_ROUTES) * 2,
        "student_assignments": len(assignment_map) * 2,
    }


def main() -> None:
    if SessionLocal is None:
        raise RuntimeError("Database is not configured.")
    with SessionLocal() as db:
        counts = seed_database(db)
        print("Synthetic seed completed:", counts)


if __name__ == "__main__":
    main()
