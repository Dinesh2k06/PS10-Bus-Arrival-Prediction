"""Add stop lifecycle status fields to trip_stops

Revision ID: a1b2c3d4e5f7
Revises: f1a2b3c4d5e6
Create Date: 2026-12-21 16:20:00.000000
"""

from alembic import op
import sqlalchemy as sa

revision = "a1b2c3d4e5f7"
down_revision = "f1a2b3c4d5e6"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "trip_stops",
        sa.Column(
            "lifecycle_status",
            sa.String(length=24),
            server_default="UPCOMING",
            nullable=False,
        ),
    )
    op.add_column(
        "trip_stops",
        sa.Column("passed_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "trip_stops",
        sa.Column(
            "reconciled_from_gps_outage",
            sa.Boolean(),
            server_default="false",
            nullable=False,
        ),
    )
    op.execute(
        "UPDATE trip_stops SET lifecycle_status = 'ARRIVED_CONFIRMED' "
        "WHERE actual_arrival_at IS NOT NULL"
    )


def downgrade() -> None:
    op.drop_column("trip_stops", "reconciled_from_gps_outage")
    op.drop_column("trip_stops", "passed_at")
    op.drop_column("trip_stops", "lifecycle_status")
