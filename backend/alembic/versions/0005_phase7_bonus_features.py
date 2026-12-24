"""Add preferred_language to users and group ordering tables

Revision ID: 0005_phase7_bonus_features
Revises: 0004_phase5_conversations
Create Date: 2026-12-24 09:00:00+00:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "0005_phase7_bonus_features"
down_revision: Union[str, None] = "0004_phase5_conversations"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column(
            "preferred_language",
            sa.String(length=16),
            nullable=False,
            server_default=sa.text("'en'"),
        ),
    )
    op.create_check_constraint(
        "ck_users_preferred_language",
        "users",
        "preferred_language IN ('en', 'hinglish', 'hi')",
    )

    op.create_table(
        "group_orders",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("host_user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("restaurant_id", sa.String(length=16), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column(
            "status",
            sa.String(length=24),
            nullable=False,
            server_default=sa.text("'OPEN'"),
        ),
        sa.Column("group_budget", sa.Integer(), nullable=True),
        sa.Column(
            "version",
            sa.Integer(),
            nullable=False,
            server_default=sa.text("1"),
        ),
        sa.Column("order_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.CheckConstraint(
            "status IN ('OPEN', 'CHECKOUT_PENDING', 'ORDERED', 'CLOSED', 'EXPIRED')",
            name="ck_group_orders_status",
        ),
        sa.CheckConstraint(
            "group_budget IS NULL OR group_budget > 0",
            name="ck_group_orders_budget_positive",
        ),
        sa.ForeignKeyConstraint(["host_user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["restaurant_id"], ["restaurants.id"], ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(["order_id"], ["orders.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_group_orders_host_user_id", "group_orders", ["host_user_id"], unique=False
    )
    op.create_index(
        "ix_group_orders_restaurant_id", "group_orders", ["restaurant_id"], unique=False
    )

    op.create_table(
        "group_order_invites",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("group_order_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("created_by_user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.ForeignKeyConstraint(
            ["group_order_id"], ["group_orders.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["created_by_user_id"], ["users.id"], ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("token_hash"),
    )
    op.create_index(
        "ix_group_order_invites_group_order_id",
        "group_order_invites",
        ["group_order_id"],
        unique=False,
    )
    op.create_index(
        "ix_group_order_invites_token_hash",
        "group_order_invites",
        ["token_hash"],
        unique=True,
    )

    op.create_table(
        "group_order_members",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("group_order_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("role", sa.String(length=16), nullable=False),
        sa.Column("display_name", sa.String(length=120), nullable=False),
        sa.Column("diet_snapshot", sa.String(length=16), nullable=False),
        sa.Column(
            "allergens_snapshot",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column(
            "joined_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.CheckConstraint(
            "role IN ('host', 'participant')", name="ck_group_order_members_role"
        ),
        sa.ForeignKeyConstraint(
            ["group_order_id"], ["group_orders.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "group_order_id", "user_id", name="uq_group_order_members_group_user"
        ),
    )
    op.create_index(
        "ix_group_order_members_group_order_id",
        "group_order_members",
        ["group_order_id"],
        unique=False,
    )
    op.create_index(
        "ix_group_order_members_user_id",
        "group_order_members",
        ["user_id"],
        unique=False,
    )

    op.create_table(
        "group_order_items",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("group_order_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("member_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("dish_id", sa.String(length=16), nullable=False),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.Column("unit_price_snapshot", sa.Integer(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.CheckConstraint(
            "quantity > 0", name="ck_group_order_items_quantity_positive"
        ),
        sa.ForeignKeyConstraint(
            ["group_order_id"], ["group_orders.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["member_id"], ["group_order_members.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["dish_id"], ["dishes.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "group_order_id",
            "user_id",
            "dish_id",
            name="uq_group_order_items_group_user_dish",
        ),
    )
    op.create_index(
        "ix_group_order_items_group_order_id",
        "group_order_items",
        ["group_order_id"],
        unique=False,
    )
    op.create_index(
        "ix_group_order_items_member_id",
        "group_order_items",
        ["member_id"],
        unique=False,
    )
    op.create_index(
        "ix_group_order_items_user_id",
        "group_order_items",
        ["user_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_table("group_order_items")
    op.drop_table("group_order_members")
    op.drop_table("group_order_invites")
    op.drop_table("group_orders")
    op.drop_constraint("ck_users_preferred_language", "users", type_="check")
    op.drop_column("users", "preferred_language")
