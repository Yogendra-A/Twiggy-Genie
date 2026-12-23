"""Add Phase 3 confirmation hardening fields

Revision ID: 0003_phase3_confirm_hardening
Revises: 0002_phase2_confirm_orders
Create Date: 2026-12-23 17:15:00+00:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "0003_phase3_confirm_hardening"
down_revision: Union[str, None] = "0002_phase2_confirm_orders"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "order_confirmations",
        sa.Column("high_value_challenge_token", sa.String(length=64), nullable=True),
    )
    op.add_column(
        "order_confirmations",
        sa.Column("high_value_confirmed_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "order_confirmations",
        sa.Column(
            "user_diet_snapshot",
            sa.String(length=16),
            server_default=sa.text("'veg'"),
            nullable=False,
        ),
    )
    op.add_column(
        "order_confirmations",
        sa.Column(
            "user_allergens_snapshot",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
    )
    op.add_column(
        "order_confirmations",
        sa.Column("explicit_max_budget", sa.Integer(), nullable=True),
    )
    op.create_unique_constraint(
        "uq_order_confirmations_high_value_challenge_token",
        "order_confirmations",
        ["high_value_challenge_token"],
    )


def downgrade() -> None:
    op.drop_constraint(
        "uq_order_confirmations_high_value_challenge_token",
        "order_confirmations",
        type_="unique",
    )
    op.drop_column("order_confirmations", "explicit_max_budget")
    op.drop_column("order_confirmations", "user_allergens_snapshot")
    op.drop_column("order_confirmations", "user_diet_snapshot")
    op.drop_column("order_confirmations", "high_value_confirmed_at")
    op.drop_column("order_confirmations", "high_value_challenge_token")
