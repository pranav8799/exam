"""One checkout attempt with a payment gateway (Cashfree today).

The amount is copied from the plan on our side when the order is created, so a payment is only accepted
for exactly that amount, and an order activates a subscription at most once (subscription_id is set then).
"""
from datetime import datetime, timezone
from decimal import Decimal
from enum import Enum
from typing import Optional

from sqlalchemy import String
from sqlmodel import Column, Field, Index, SQLModel

from app.db.models.types import BigIntPK, DateTimeTZ, PortableJSON


class PaymentOrderStatus(str, Enum):
    CREATED = "CREATED"  # order made, student not finished paying yet
    PAID = "PAID"  # gateway confirmed payment and the subscription is active
    FAILED = "FAILED"  # payment failed, was cancelled, or the order expired


class PaymentOrder(SQLModel, table=True):
    __tablename__ = "payment_orders"
    __table_args__ = (
        Index("ix_payment_orders_order_id", "order_id", unique=True),
        Index("ix_payment_orders_user_created", "user_id", "created_at"),
    )

    id: Optional[int] = Field(default=None, primary_key=True, sa_type=BigIntPK)
    order_id: str = Field(max_length=64, description="Our order id, also used as the gateway's order_id")
    user_id: int = Field(foreign_key="users.id", index=True)
    plan_id: int = Field(foreign_key="subscription_plans.id", index=True)
    gateway: str = Field(default="CASHFREE", max_length=30)
    amount: Decimal = Field(max_digits=10, decimal_places=2, description="Rupees, copied from the plan")
    currency: str = Field(default="INR", max_length=10)
    status: str = Field(
        default=PaymentOrderStatus.CREATED.value,
        sa_column=Column(String(20), nullable=False, index=True),
    )
    payment_session_id: Optional[str] = Field(default=None)
    gateway_payment_id: Optional[str] = Field(default=None, max_length=100)
    subscription_id: Optional[int] = Field(default=None, foreign_key="user_subscriptions.id")
    last_gateway_response: Optional[dict] = Field(default=None, sa_column=Column(PortableJSON))
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc), sa_type=DateTimeTZ)
    paid_at: Optional[datetime] = Field(default=None, sa_type=DateTimeTZ)
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc), sa_type=DateTimeTZ)
