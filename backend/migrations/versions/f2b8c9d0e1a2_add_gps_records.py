"""Add gps_records table with composite FKs and RLS

Revision ID: f2b8c9d0e1a2
Revises: e1a4b2c3d4f5
Create Date: 2026-12-19 10:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "f2b8c9d0e1a2"
down_revision: Union[str, None] = "e1a4b2c3d4f5"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_unique_constraint(
        "uq_trips_id_bus_school", "trips", ["id", "bus_id", "school_id"]
    )

    op.create_table(
        "gps_records",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("school_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("bus_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("trip_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("sequence_number", sa.Integer(), nullable=False),
        sa.Column("latitude", sa.Float(), nullable=False),
        sa.Column("longitude", sa.Float(), nullable=False),
        sa.Column("speed_kmh", sa.Float(), nullable=False),
        sa.Column("recorded_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "received_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "validation_status",
            sa.Enum("ACCEPTED", "REJECTED", "QUARANTINED", name="gps_validation_status"),
            nullable=False,
        ),
        sa.Column("rejection_reason", sa.String(length=255), nullable=True),
        sa.CheckConstraint("sequence_number >= 0", name="ck_gps_records_seq_nonneg"),
        sa.ForeignKeyConstraint(["school_id"], ["schools.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(
            ["trip_id", "bus_id", "school_id"],
            ["trips.id", "trips.bus_id", "trips.school_id"],
            ondelete="CASCADE",
            name="fk_gps_records_trip_bus_school",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("trip_id", "sequence_number", name="uq_gps_records_trip_seq"),
    )
    op.create_index(
        "ix_gps_records_school_received",
        "gps_records",
        ["school_id", "received_at"],
        unique=False,
    )
    op.create_index(
        "ix_gps_records_trip_status_recorded",
        "gps_records",
        ["trip_id", "validation_status", "recorded_at"],
        unique=False,
    )

    # Grant runtime role access and enable Row-Level Security
    op.execute(
        "GRANT SELECT, INSERT, UPDATE, DELETE ON gps_records TO ps10_app_runtime;"
    )
    op.execute("ALTER TABLE gps_records ENABLE ROW LEVEL SECURITY;")
    op.execute(
        """
        CREATE POLICY gps_records_admin_policy ON gps_records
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
        CREATE POLICY gps_records_parent_policy ON gps_records
        FOR SELECT
        USING (
            current_setting('app.current_role', true) = 'PARENT'
            AND school_id::text = current_setting('app.current_school_id', true)
            AND validation_status = 'ACCEPTED'
            AND EXISTS (
                SELECT 1
                FROM trips t
                JOIN student_assignments sa ON sa.schedule_id = t.schedule_id
                JOIN parent_student_links psl ON psl.student_id = sa.student_id
                WHERE t.id = gps_records.trip_id
                  AND sa.is_active = true
                  AND psl.parent_user_id::text = current_setting('app.current_user_id', true)
            )
        );
        """
    )


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS gps_records_parent_policy ON gps_records;")
    op.execute("DROP POLICY IF EXISTS gps_records_admin_policy ON gps_records;")
    op.execute("ALTER TABLE gps_records DISABLE ROW LEVEL SECURITY;")
    op.drop_index("ix_gps_records_trip_status_recorded", table_name="gps_records")
    op.drop_index("ix_gps_records_school_received", table_name="gps_records")
    op.drop_table("gps_records")
    op.execute("DROP TYPE IF EXISTS gps_validation_status;")
    op.drop_constraint("uq_trips_id_bus_school", "trips", type_="unique")
