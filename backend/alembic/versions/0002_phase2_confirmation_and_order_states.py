"""Add confirmation invalidation and unique order status event constraint

Revision ID: 0002_phase2_confirmation_and_order_states
Revises: 0001_initial_schema
Create Date: 2026-12-23 17:00:00+00:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0002_phase2_confirm_orders"
down_revision: Union[str, None] = "0001_initial_schema"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "order_confirmations",
        sa.Column("invalidated_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_unique_constraint(
        "uq_order_status_events_order_status",
        "order_status_events",
        ["order_id", "status"],
    )


def downgrade() -> None:
    op.drop_constraint(
        "uq_order_status_events_order_status",
        "order_status_events",
        type_="unique",
    )
    op.drop_column("order_confirmations", "invalidated_at")
