"""Cashfree Payment Gateway: one-time payments that activate a Pro subscription.

Flow
1. create_order: the student picks a plan; we make a Cashfree order for the plan's price (taken from our
   database, never from the browser) and return its payment_session_id for Cashfree's checkout.
2. The student pays on Cashfree's page and is sent back to /billing?order_id=...
3. confirm_order (return page) and handle_webhook (server-to-server) both ask Cashfree for the order;
   when Cashfree says PAID for the right amount, activate() starts or extends the subscription.
   activate() runs at most once per order, so a refresh or a repeated webhook can't double-credit.

Keys live in settings (CASHFREE_APP_ID / CASHFREE_SECRET_KEY / CASHFREE_ENV). Without keys every call
raises PaymentsDisabled and the app keeps showing "Online payment coming soon".
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import re
import secrets
import time
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any, Dict, Optional

import httpx
from sqlmodel import select
from sqlmodel.ext.asyncio.session import AsyncSession

from app.config.logger import setup_logger
from app.config.settings import get_settings
from app.db.models.payment_order import PaymentOrder, PaymentOrderStatus
from app.db.models.subscription import (
    BillingInterval,
    SubscriptionPlan,
    SubscriptionSource,
    SubscriptionStatus,
    UserSubscription,
)
from app.db.models.subscription_audit import SubscriptionAuditAction
from app.db.models.user import StudentProfile, SubscriptionTier, User

logger = setup_logger("CashfreeService")

API_VERSION = "2023-08-01"
BASE_URLS = {"sandbox": "https://sandbox.cashfree.com/pg", "production": "https://api.cashfree.com/pg"}
PHONE_RE = re.compile(r"^[6-9]\d{9}$")
PERIOD_DAYS = {BillingInterval.MONTHLY: 30, BillingInterval.YEARLY: 365, BillingInterval.LIFETIME: 365 * 100}


class PaymentsDisabled(Exception):
    """Cashfree keys are not configured."""


class PaymentError(Exception):
    """Something the student can act on (bad phone, plan gone, gateway refused)."""


def environment() -> str:
    env = (get_settings().CASHFREE_ENV or "sandbox").strip().lower()
    return "production" if env in ("production", "prod", "live") else "sandbox"


def is_enabled() -> bool:
    s = get_settings()
    return bool(s.CASHFREE_APP_ID and s.CASHFREE_SECRET_KEY)


def _headers() -> Dict[str, str]:
    s = get_settings()
    if not is_enabled():
        raise PaymentsDisabled()
    return {
        "x-client-id": s.CASHFREE_APP_ID,
        "x-client-secret": s.CASHFREE_SECRET_KEY,
        "x-api-version": API_VERSION,
        "Content-Type": "application/json",
        "Accept": "application/json",
    }


async def _cashfree(method: str, path: str, json: Optional[dict] = None) -> Dict[str, Any]:
    url = f"{BASE_URLS[environment()]}{path}"
    async with httpx.AsyncClient(timeout=20) as client:
        res = await client.request(method, url, headers=_headers(), json=json)
    try:
        body = res.json()
    except ValueError:
        body = {"message": res.text[:300]}
    if res.status_code >= 400:
        logger.warning(f"Cashfree {method} {path} -> {res.status_code}: {body}")
        raise PaymentError(body.get("message") or f"Payment gateway error ({res.status_code}).")
    return body


def normalise_phone(raw: Optional[str]) -> Optional[str]:
    """10-digit Indian mobile number, or None when it isn't one ('+91 98765-43210' -> '9876543210')."""
    digits = re.sub(r"\D", "", raw or "")
    if len(digits) == 12 and digits.startswith("91"):
        digits = digits[2:]
    return digits if PHONE_RE.match(digits) else None


async def create_order(
    session: AsyncSession, user: User, plan_code: str, phone: Optional[str], return_base_url: str
) -> PaymentOrder:
    """Make a Cashfree order for an active paid plan. Saves the phone on the user if they had none."""
    if not is_enabled():
        raise PaymentsDisabled()
    plan = (await session.exec(
        select(SubscriptionPlan).where(SubscriptionPlan.plan_code == plan_code, SubscriptionPlan.is_active == True)  # noqa: E712
    )).first()
    if not plan or plan.price_cents <= 0:
        raise PaymentError("This plan isn't available to buy.")

    customer_phone = normalise_phone(phone) or normalise_phone(getattr(user, "phone", None))
    if not customer_phone:
        raise PaymentError("Enter a 10-digit mobile number to pay.")
    if not normalise_phone(getattr(user, "phone", None)):
        # The request's user may be a cached copy; update the row through this session
        db_user = await session.get(User, user.id)
        if db_user is not None:
            db_user.phone = customer_phone
            session.add(db_user)

    order_id = f"EP{user.id}_{int(time.time())}_{secrets.token_hex(3)}"
    amount = (Decimal(plan.price_cents) / 100).quantize(Decimal("0.01"))
    payload: Dict[str, Any] = {
        "order_id": order_id,
        "order_amount": float(amount),
        "order_currency": plan.currency or "INR",
        "customer_details": {
            "customer_id": f"user_{user.id}",
            "customer_phone": customer_phone,
            "customer_email": user.email,
            "customer_name": (user.full_name or "")[:100] or None,
        },
        "order_meta": {"return_url": f"{return_base_url.rstrip('/')}/billing?order_id={order_id}"},
        "order_note": f"ExamPlanner {plan.name}",
        "order_tags": {"plan_code": plan.plan_code, "user_id": str(user.id)},
    }
    webhook = (get_settings().CASHFREE_WEBHOOK_URL or "").strip()
    if webhook.startswith("https://"):
        payload["order_meta"]["notify_url"] = webhook

    body = await _cashfree("POST", "/orders", payload)
    order = PaymentOrder(
        order_id=order_id,
        user_id=user.id,
        plan_id=plan.id,
        amount=amount,
        currency=plan.currency or "INR",
        payment_session_id=body.get("payment_session_id"),
        last_gateway_response=_slim(body),
    )
    session.add(order)
    await session.commit()
    await session.refresh(order)
    logger.info(f"Cashfree order {order_id} created for user {user.id}, plan {plan.plan_code}, amount {amount}")
    return order


async def confirm_order(session: AsyncSession, order: PaymentOrder) -> PaymentOrder:
    """Ask Cashfree for the order's status and activate the subscription when it's paid."""
    if order.status == PaymentOrderStatus.PAID.value:
        return order
    body = await _cashfree("GET", f"/orders/{order.order_id}")
    order.last_gateway_response = _slim(body)
    order.updated_at = datetime.now(timezone.utc)
    status = str(body.get("order_status") or "").upper()
    paid_amount = Decimal(str(body.get("order_amount") or "0")).quantize(Decimal("0.01"))

    if status == "PAID":
        if paid_amount != Decimal(order.amount).quantize(Decimal("0.01")):
            logger.error(f"Cashfree order {order.order_id}: paid {paid_amount} but expected {order.amount}; not activating")
            order.status = PaymentOrderStatus.FAILED.value
            session.add(order)
            await session.commit()
            return order
        await activate(session, order)
    elif status in ("EXPIRED", "TERMINATED", "TERMINATION_REQUESTED"):
        order.status = PaymentOrderStatus.FAILED.value
        session.add(order)
        await session.commit()
    else:  # ACTIVE: not paid yet
        session.add(order)
        await session.commit()
    return order


async def activate(session: AsyncSession, order: PaymentOrder) -> None:
    """Start (or extend) the student's Pro subscription for a paid order. Runs at most once per order."""
    # Re-read under a row lock so two confirmations at once can't both activate
    locked = (await session.exec(
        select(PaymentOrder)
        .where(PaymentOrder.id == order.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )).first()
    if not locked or locked.status == PaymentOrderStatus.PAID.value:
        return
    plan = await session.get(SubscriptionPlan, locked.plan_id)
    if not plan:
        logger.error(f"Cashfree order {locked.order_id}: plan {locked.plan_id} is gone; not activating")
        return

    now = datetime.now(timezone.utc)
    days = PERIOD_DAYS.get(BillingInterval(plan.billing_interval), 30)
    current = (await session.exec(
        select(UserSubscription)
        .where(UserSubscription.user_id == locked.user_id, UserSubscription.status == SubscriptionStatus.ACTIVE)
        .order_by(UserSubscription.current_period_end.desc())
    )).first()
    # Paying again while subscribed adds the new period after the current one ends. An upgrade
    # (Plan 1 -> Plan 2) starts now instead, so the student gets what they paid for straight away.
    start = now
    from app.services.free_plan import plan_level_of
    current_plan = await session.get(SubscriptionPlan, current.plan_id) if current else None
    upgrade = current_plan is not None and plan_level_of(plan) > plan_level_of(current_plan)
    if current and current.current_period_end and not upgrade:
        end_existing = current.current_period_end
        if end_existing.tzinfo is None:
            end_existing = end_existing.replace(tzinfo=timezone.utc)
        start = max(now, end_existing)

    sub = UserSubscription(
        user_id=locked.user_id,
        plan_id=plan.id,
        status=SubscriptionStatus.ACTIVE,
        source=SubscriptionSource.PAYMENT.value,
        payment_gateway="CASHFREE",
        gateway_subscription_id=locked.order_id,
        current_period_start=start,
        current_period_end=start + timedelta(days=days),
        original_price=Decimal(plan.price_cents),
        discounted_price=Decimal(locked.amount) * 100,
    )
    session.add(sub)
    await session.flush()

    profile = (await session.exec(select(StudentProfile).where(StudentProfile.user_id == locked.user_id))).first()
    if profile:
        profile.subscription_tier = SubscriptionTier.PREMIUM
        session.add(profile)
    else:
        session.add(StudentProfile(user_id=locked.user_id, subscription_tier=SubscriptionTier.PREMIUM))

    locked.status = PaymentOrderStatus.PAID.value
    locked.subscription_id = sub.id
    locked.paid_at = now
    locked.updated_at = now
    session.add(locked)
    await session.commit()
    order.status = locked.status
    order.subscription_id = sub.id

    from app.services.subscription_audit_service import log_subscription_action
    await log_subscription_action(
        session,
        action=SubscriptionAuditAction.SUBSCRIPTION_PAYMENT_CREATED,
        actor_id=locked.user_id,
        target_user_id=locked.user_id,
        target_plan_id=plan.id,
        target_subscription_id=sub.id,
        metadata={"gateway": "CASHFREE", "order_id": locked.order_id, "amount": str(locked.amount)},
    )
    logger.info(f"Cashfree order {locked.order_id} paid: subscription {sub.id} active until {sub.current_period_end.date()}")


def verify_webhook_signature(raw_body: bytes, timestamp: str, signature: str) -> bool:
    """Cashfree signs webhooks as base64(HMAC-SHA256(secret, timestamp + raw body))."""
    secret = get_settings().CASHFREE_SECRET_KEY
    if not (secret and timestamp and signature):
        return False
    digest = hmac.new(secret.encode(), timestamp.encode() + raw_body, hashlib.sha256).digest()
    return hmac.compare_digest(base64.b64encode(digest).decode(), signature)


async def handle_webhook(session: AsyncSession, payload: Dict[str, Any]) -> Optional[str]:
    """Confirm the order named in a (signature-checked) webhook. Returns the order's status, if known."""
    order_id = ((payload.get("data") or {}).get("order") or {}).get("order_id")
    if not order_id:
        return None
    order = (await session.exec(select(PaymentOrder).where(PaymentOrder.order_id == order_id))).first()
    if not order:
        logger.warning(f"Cashfree webhook for unknown order {order_id}")
        return None
    # Never trust the webhook body for the outcome: ask Cashfree directly
    order = await confirm_order(session, order)
    return order.status


def _slim(body: Dict[str, Any]) -> Dict[str, Any]:
    """The parts of a Cashfree order worth keeping for support (no customer details)."""
    keys = ("cf_order_id", "order_id", "order_status", "order_amount", "order_currency", "order_expiry_time", "created_at")
    return {k: body.get(k) for k in keys if k in body}
