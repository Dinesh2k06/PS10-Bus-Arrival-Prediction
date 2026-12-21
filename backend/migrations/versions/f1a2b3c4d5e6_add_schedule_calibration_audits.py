"""Add schedule_calibration_audits table for rollback and auditability

Revision ID: f1a2b3c4d5e6
Revises: e7f8a9b0c1d2
Create Date: 2026-12-21 15:50:00.000000
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "f1a2b3c4d5e6"
down_revision = "e7f8a9b0c1d2"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "schedule_calibration_audits",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("school_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("schedule_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("applied_by_user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("previous_departure_time", sa.Time(), nullable=False),
        sa.Column("new_departure_time", sa.Time(), nullable=False),
        sa.Column("previous_stops_snapshot", sa.JSON(), nullable=False),
        sa.Column("new_stops_snapshot", sa.JSON(), nullable=False),
        sa.Column("calibration_params", sa.JSON(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["school_id"], ["schools.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["schedule_id"], ["schedules.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["applied_by_user_id"], ["users.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_sca_school_schedule",
        "schedule_calibration_audits",
        ["school_id", "schedule_id"],
    )


def downgrade() -> None:
    op.drop_index("ix_sca_school_schedule", table_name="schedule_calibration_audits")
    op.drop_table("schedule_calibration_audits")
