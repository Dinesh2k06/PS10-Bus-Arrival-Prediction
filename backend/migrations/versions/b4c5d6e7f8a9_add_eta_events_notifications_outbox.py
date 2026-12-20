"""Add eta_predictions, events, notifications, and event_outbox tables

Revision ID: b4c5d6e7f8a9
Revises: a3b4c5d6e7f8
Create Date: 2026-12-20 14:15:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "b4c5d6e7f8a9"
down_revision: Union[str, None] = "a3b4c5d6e7f8"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "eta_predictions",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("school_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("trip_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("target_stop_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("source_gps_record_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("model_version", sa.String(length=64), nullable=True),
        sa.Column("prediction_timestamp", sa.DateTime(timezone=True), nullable=False),
        sa.Column("observation_timestamp", sa.DateTime(timezone=True), nullable=True),
        sa.Column("predicted_arrival", sa.DateTime(timezone=True), nullable=True),
        sa.Column("predicted_remaining_seconds", sa.Float(), nullable=True),
        sa.Column("prediction_method", sa.String(length=32), nullable=False),
        sa.Column("gps_freshness", sa.String(length=32), nullable=False),
        sa.Column("qualitative_confidence", sa.String(length=32), nullable=False),
        sa.Column("scheduled_arrival", sa.DateTime(timezone=True), nullable=True),
        sa.Column("delay_minutes", sa.Float(), nullable=True),
        sa.Column("delay_flag", sa.Boolean(), nullable=True),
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
        sa.ForeignKeyConstraint(["trip_id"], ["trips.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["target_stop_id"], ["stops.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(
            ["source_gps_record_id"], ["gps_records.id"], ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_eta_predictions_school_id", "eta_predictions", ["school_id"])
    op.create_index("ix_eta_predictions_trip_id", "eta_predictions", ["trip_id"])
    op.create_index(
        "ix_eta_predictions_target_stop_id", "eta_predictions", ["target_stop_id"]
    )
    op.create_index(
        "ix_eta_predictions_trip_stop_time",
        "eta_predictions",
        ["trip_id", "target_stop_id", "prediction_timestamp"],
    )

    op.create_table(
        "events",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("logical_event_id", sa.String(length=160), nullable=False),
        sa.Column("school_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("trip_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("stop_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("event_type", sa.String(length=32), nullable=False),
        sa.Column("event_timestamp", sa.DateTime(timezone=True), nullable=False),
        sa.Column("payload", sa.JSON(), nullable=False),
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
        sa.ForeignKeyConstraint(["trip_id"], ["trips.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["stop_id"], ["stops.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("logical_event_id", name="uq_events_logical_id"),
    )
    op.create_index("ix_events_school_id", "events", ["school_id"])
    op.create_index("ix_events_trip_id", "events", ["trip_id"])
    op.create_index("ix_events_trip_type", "events", ["trip_id", "event_type"])

    op.create_table(
        "notifications",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("event_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("recipient_user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("school_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("trip_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("stop_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("notification_type", sa.String(length=32), nullable=False),
        sa.Column("message", sa.String(length=500), nullable=False),
        sa.Column("read_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("delivery_status", sa.String(length=32), nullable=False),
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
        sa.ForeignKeyConstraint(["event_id"], ["events.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["recipient_user_id"], ["users.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["school_id"], ["schools.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["trip_id"], ["trips.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["stop_id"], ["stops.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "event_id",
            "recipient_user_id",
            name="uq_notifications_event_recipient",
        ),
    )
    op.create_index(
        "ix_notifications_recipient_user_id", "notifications", ["recipient_user_id"]
    )
    op.create_index("ix_notifications_school_id", "notifications", ["school_id"])
    op.create_index(
        "ix_notifications_recipient_created",
        "notifications",
        ["recipient_user_id", "created_at"],
    )

    op.create_table(
        "event_outbox",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("event_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("school_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("delivery_status", sa.String(length=32), nullable=False),
        sa.Column("attempt_count", sa.Integer(), nullable=False),
        sa.Column("next_attempt_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_error", sa.String(length=500), nullable=True),
        sa.Column("processed_at", sa.DateTime(timezone=True), nullable=True),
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
        sa.ForeignKeyConstraint(["event_id"], ["events.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["school_id"], ["schools.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("event_id", name="uq_event_outbox_event_id"),
    )
    op.create_index("ix_event_outbox_school_id", "event_outbox", ["school_id"])
    op.create_index(
        "ix_event_outbox_status_next",
        "event_outbox",
        ["delivery_status", "next_attempt_at"],
    )

    # Grant runtime role permissions & enable RLS on notifications
    op.execute(
        "GRANT SELECT, INSERT, UPDATE, DELETE ON eta_predictions, events, notifications, event_outbox TO ps10_app_runtime;"
    )
    op.execute("ALTER TABLE notifications ENABLE ROW LEVEL SECURITY;")
    op.execute(
        """
        CREATE POLICY notifications_admin_policy ON notifications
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
        CREATE POLICY notifications_parent_policy ON notifications
        USING (
            current_setting('app.current_role', true) = 'PARENT'
            AND recipient_user_id::text = current_setting('app.current_user_id', true)
            AND school_id::text = current_setting('app.current_school_id', true)
        )
        WITH CHECK (
            current_setting('app.current_role', true) = 'PARENT'
            AND recipient_user_id::text = current_setting('app.current_user_id', true)
            AND school_id::text = current_setting('app.current_school_id', true)
        );
        """
    )


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS notifications_parent_policy ON notifications;")
    op.execute("DROP POLICY IF EXISTS notifications_admin_policy ON notifications;")
    op.execute("ALTER TABLE notifications DISABLE ROW LEVEL SECURITY;")
    op.drop_table("event_outbox")
    op.drop_table("notifications")
    op.drop_table("events")
    op.drop_table("eta_predictions")
