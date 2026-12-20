"""Add student and journey context columns to notifications

Revision ID: e7f8a9b0c1d2
Revises: d6e7f8a9b0c1
Create Date: 2026-12-20 17:30:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "e7f8a9b0c1d2"
down_revision: Union[str, None] = "d6e7f8a9b0c1"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("notifications", sa.Column("student_ids", sa.JSON(), nullable=True))
    op.add_column("notifications", sa.Column("student_names", sa.JSON(), nullable=True))
    op.add_column(
        "notifications", sa.Column("bus_code", sa.String(length=32), nullable=True)
    )
    op.add_column(
        "notifications", sa.Column("direction", sa.String(length=16), nullable=True)
    )
    op.add_column(
        "notifications", sa.Column("stop_name", sa.String(length=120), nullable=True)
    )
    op.add_column(
        "notifications",
        sa.Column("expected_arrival", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column("notifications", sa.Column("delay_minutes", sa.Float(), nullable=True))


def downgrade() -> None:
    op.drop_column("notifications", "delay_minutes")
    op.drop_column("notifications", "expected_arrival")
    op.drop_column("notifications", "stop_name")
    op.drop_column("notifications", "direction")
    op.drop_column("notifications", "bus_code")
    op.drop_column("notifications", "student_names")
    op.drop_column("notifications", "student_ids")
