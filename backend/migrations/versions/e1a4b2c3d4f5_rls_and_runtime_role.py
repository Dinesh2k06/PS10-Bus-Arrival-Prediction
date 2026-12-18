"""Enable PostgreSQL Row-Level Security and restricted runtime role

Revision ID: e1a4b2c3d4f5
Revises: d9fc0db58fd4
Create Date: 2026-12-18 16:00:00.000000

"""
from typing import Sequence, Union

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "e1a4b2c3d4f5"
down_revision: Union[str, None] = "d9fc0db58fd4"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

RLS_TABLES = (
    "students",
    "parent_student_links",
    "student_assignments",
    "trips",
    "deletion_requests",
)


def upgrade() -> None:
    op.execute(
        """
        DO $$
        BEGIN
            IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'ps10_app_runtime') THEN
                CREATE ROLE ps10_app_runtime NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;
            END IF;
        END
        $$;
        """
    )
    op.execute("GRANT USAGE ON SCHEMA public TO ps10_app_runtime;")
    op.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO ps10_app_runtime;")

    for table in RLS_TABLES:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY;")

    # students: ADMIN sees all in school; PARENT sees linked children only
    op.execute(
        """
        CREATE POLICY students_admin_policy ON students
        USING (
            current_setting('app.current_role', true) = 'ADMIN'
            AND school_id::text = current_setting('app.current_school_id', true)
        )
        WITH CHECK (
            current_setting('app.current_role', true) = 'ADMIN'
            AND school_id::text = current_setting('app.current_school_id', true)
        );
        """
    )
    op.execute(
        """
        CREATE POLICY students_parent_policy ON students
        FOR SELECT
        USING (
            current_setting('app.current_role', true) = 'PARENT'
            AND school_id::text = current_setting('app.current_school_id', true)
            AND EXISTS (
                SELECT 1 FROM parent_student_links psl
                WHERE psl.student_id = students.id
                  AND psl.parent_user_id::text = current_setting('app.current_user_id', true)
            )
        );
        """
    )

    # parent_student_links: ADMIN sees all in school; PARENT sees own links only
    op.execute(
        """
        CREATE POLICY psl_admin_policy ON parent_student_links
        USING (
            current_setting('app.current_role', true) = 'ADMIN'
            AND school_id::text = current_setting('app.current_school_id', true)
        )
        WITH CHECK (
            current_setting('app.current_role', true) = 'ADMIN'
            AND school_id::text = current_setting('app.current_school_id', true)
        );
        """
    )
    op.execute(
        """
        CREATE POLICY psl_parent_policy ON parent_student_links
        FOR SELECT
        USING (
            current_setting('app.current_role', true) = 'PARENT'
            AND school_id::text = current_setting('app.current_school_id', true)
            AND parent_user_id::text = current_setting('app.current_user_id', true)
        );
        """
    )

    # student_assignments: ADMIN sees all in school; PARENT sees linked children's assignments
    op.execute(
        """
        CREATE POLICY sa_admin_policy ON student_assignments
        USING (
            current_setting('app.current_role', true) = 'ADMIN'
            AND school_id::text = current_setting('app.current_school_id', true)
        )
        WITH CHECK (
            current_setting('app.current_role', true) = 'ADMIN'
            AND school_id::text = current_setting('app.current_school_id', true)
        );
        """
    )
    op.execute(
        """
        CREATE POLICY sa_parent_policy ON student_assignments
        FOR SELECT
        USING (
            current_setting('app.current_role', true) = 'PARENT'
            AND school_id::text = current_setting('app.current_school_id', true)
            AND EXISTS (
                SELECT 1 FROM parent_student_links psl
                WHERE psl.student_id = student_assignments.student_id
                  AND psl.parent_user_id::text = current_setting('app.current_user_id', true)
            )
        );
        """
    )

    # trips: ADMIN sees all in school; PARENT sees trips for schedules their children are assigned to
    op.execute(
        """
        CREATE POLICY trips_admin_policy ON trips
        USING (
            current_setting('app.current_role', true) = 'ADMIN'
            AND school_id::text = current_setting('app.current_school_id', true)
        )
        WITH CHECK (
            current_setting('app.current_role', true) = 'ADMIN'
            AND school_id::text = current_setting('app.current_school_id', true)
        );
        """
    )
    op.execute(
        """
        CREATE POLICY trips_parent_policy ON trips
        FOR SELECT
        USING (
            current_setting('app.current_role', true) = 'PARENT'
            AND school_id::text = current_setting('app.current_school_id', true)
            AND EXISTS (
                SELECT 1
                FROM student_assignments sa
                JOIN parent_student_links psl ON psl.student_id = sa.student_id
                WHERE sa.schedule_id = trips.schedule_id
                  AND sa.is_active = true
                  AND psl.parent_user_id::text = current_setting('app.current_user_id', true)
            )
        );
        """
    )

    # deletion_requests: ADMIN sees/updates all in school; PARENT sees/creates own requests
    op.execute(
        """
        CREATE POLICY deletion_admin_policy ON deletion_requests
        USING (
            current_setting('app.current_role', true) = 'ADMIN'
            AND school_id::text = current_setting('app.current_school_id', true)
        )
        WITH CHECK (
            current_setting('app.current_role', true) = 'ADMIN'
            AND school_id::text = current_setting('app.current_school_id', true)
        );
        """
    )
    op.execute(
        """
        CREATE POLICY deletion_parent_policy ON deletion_requests
        USING (
            current_setting('app.current_role', true) = 'PARENT'
            AND school_id::text = current_setting('app.current_school_id', true)
            AND parent_user_id::text = current_setting('app.current_user_id', true)
        )
        WITH CHECK (
            current_setting('app.current_role', true) = 'PARENT'
            AND school_id::text = current_setting('app.current_school_id', true)
            AND parent_user_id::text = current_setting('app.current_user_id', true)
        );
        """
    )


def downgrade() -> None:
    for policy, table in (
        ("deletion_parent_policy", "deletion_requests"),
        ("deletion_admin_policy", "deletion_requests"),
        ("trips_parent_policy", "trips"),
        ("trips_admin_policy", "trips"),
        ("sa_parent_policy", "student_assignments"),
        ("sa_admin_policy", "student_assignments"),
        ("psl_parent_policy", "parent_student_links"),
        ("psl_admin_policy", "parent_student_links"),
        ("students_parent_policy", "students"),
        ("students_admin_policy", "students"),
    ):
        op.execute(f"DROP POLICY IF EXISTS {policy} ON {table};")

    for table in RLS_TABLES:
        op.execute(f"ALTER TABLE {table} DISABLE ROW LEVEL SECURITY;")
