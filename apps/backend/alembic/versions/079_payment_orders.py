"""079_payment_orders

Revision ID: 079_payment_orders
Revises: 078_question_concept_nature_tags
Create Date: 2026-12-01 00:00:00.000000

One row per checkout with the payment gateway (Cashfree). The amount is copied from the plan when the
order is made; subscription_id is set once the gateway confirms payment, so an order activates Pro once.
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "079_payment_orders"
down_revision: Union[str, None] = "078_question_concept_nature_tags"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    inspector = sa.inspect(op.get_bind())
    if "payment_orders" in inspector.get_table_names():
        return  # already created at startup by SQLModel.metadata.create_all
    op.create_table(
        "payment_orders",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("order_id", sa.String(length=64), nullable=False),
        sa.Column("user_id", sa.BigInteger(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("plan_id", sa.BigInteger(), sa.ForeignKey("subscription_plans.id"), nullable=False),
        sa.Column("gateway", sa.String(length=30), nullable=False, server_default="CASHFREE"),
        sa.Column("amount", sa.Numeric(10, 2), nullable=False),
        sa.Column("currency", sa.String(length=10), nullable=False, server_default="INR"),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="CREATED"),
        sa.Column("payment_session_id", sa.String(), nullable=True),
        sa.Column("gateway_payment_id", sa.String(length=100), nullable=True),
        sa.Column("subscription_id", sa.BigInteger(), sa.ForeignKey("user_subscriptions.id"), nullable=True),
        sa.Column("last_gateway_response", sa.JSON(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("paid_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_payment_orders_order_id", "payment_orders", ["order_id"], unique=True)
    op.create_index("ix_payment_orders_user_created", "payment_orders", ["user_id", "created_at"])
    op.create_index("ix_payment_orders_user_id", "payment_orders", ["user_id"])
    op.create_index("ix_payment_orders_plan_id", "payment_orders", ["plan_id"])
    op.create_index("ix_payment_orders_status", "payment_orders", ["status"])


def downgrade() -> None:
    inspector = sa.inspect(op.get_bind())
    if "payment_orders" in inspector.get_table_names():
        op.drop_table("payment_orders")
