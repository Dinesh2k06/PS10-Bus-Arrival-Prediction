"""Add simulation_mode and effective_departure_at to trips

Revision ID: c5d6e7f8a9b0
Revises: b4c5d6e7f8a9
Create Date: 2026-12-20 15:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "c5d6e7f8a9b0"
down_revision: Union[str, None] = "b4c5d6e7f8a9"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "trips",
        sa.Column(
            "simulation_mode",
            sa.String(length=24),
            server_default="REAL_TIME",
            nullable=False,
        ),
    )
    op.add_column(
        "trips",
        sa.Column(
            "effective_departure_at",
            sa.DateTime(timezone=True),
            nullable=True,
        ),
    )


def downgrade() -> None:
    op.drop_column("trips", "effective_departure_at")
    op.drop_column("trips", "simulation_mode")
