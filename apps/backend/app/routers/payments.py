"""Payments: buy a Pro plan with Cashfree (see app.services.cashfree_service for the flow)."""
import json
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlmodel import select
from sqlmodel.ext.asyncio.session import AsyncSession

from app.config.logger import setup_logger
from app.config.settings import get_settings
from app.core.deps import get_current_user
from app.db.models.payment_order import PaymentOrder
from app.db.models.user import User
from app.db.session import get_async_session
from app.services import cashfree_service as cf

logger = setup_logger("PaymentsRouter")
router = APIRouter(prefix="/payments/cashfree", tags=["Payments — Cashfree"])


class CreateOrderIn(BaseModel):
    plan_code: str = Field(max_length=100)
    phone: Optional[str] = Field(default=None, max_length=20, description="Needed when the profile has no mobile number")


def _return_base_url(request: Request) -> str:
    """Where Cashfree sends the student back: the app origin they paid from, if it's one of ours."""
    settings = get_settings()
    allowed = {settings.FRONTEND_URL.rstrip("/")}
    allowed |= {o.strip().rstrip("/") for o in (settings.CORS_ALLOWED_ORIGINS or "").split(",") if o.strip()}
    origin = (request.headers.get("origin") or "").rstrip("/")
    if origin in allowed:
        return origin
    if settings.ENVIRONMENT != "production" and origin.startswith(("http://localhost:", "http://127.0.0.1:")):
        return origin
    return settings.FRONTEND_URL.rstrip("/")


def _order_out(order: PaymentOrder) -> dict:
    return {
        "order_id": order.order_id,
        "status": order.status,
        "amount": str(order.amount),
        "currency": order.currency,
        "subscription_id": order.subscription_id,
    }


@router.get("/config", summary="Whether online payment is on, and the Cashfree mode for the checkout SDK")
async def payments_config():
    return {"enabled": cf.is_enabled(), "environment": cf.environment()}


@router.post("/orders", summary="Start paying for a plan: returns the Cashfree payment session")
async def create_order(
    body: CreateOrderIn,
    request: Request,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_async_session),
):
    try:
        order = await cf.create_order(session, current_user, body.plan_code, body.phone, _return_base_url(request))
    except cf.PaymentsDisabled:
        raise HTTPException(status_code=503, detail="Online payment isn't switched on yet.")
    except cf.PaymentError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {**_order_out(order), "payment_session_id": order.payment_session_id, "environment": cf.environment()}


@router.get("/orders/{order_id}", summary="Check a payment (and activate Pro once Cashfree confirms it)")
async def get_order(
    order_id: str,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_async_session),
):
    order = (await session.exec(select(PaymentOrder).where(PaymentOrder.order_id == order_id))).first()
    if not order or order.user_id != current_user.id:
        raise HTTPException(status_code=404, detail="Order not found.")
    try:
        order = await cf.confirm_order(session, order)
    except cf.PaymentsDisabled:
        raise HTTPException(status_code=503, detail="Online payment isn't switched on yet.")
    except cf.PaymentError as exc:
        raise HTTPException(status_code=502, detail=str(exc))
    return _order_out(order)


@router.post("/webhook", summary="Cashfree payment notifications (signature-checked)", include_in_schema=False)
async def webhook(request: Request, session: AsyncSession = Depends(get_async_session)):
    raw = await request.body()
    if not cf.verify_webhook_signature(
        raw, request.headers.get("x-webhook-timestamp", ""), request.headers.get("x-webhook-signature", "")
    ):
        raise HTTPException(status_code=401, detail="Bad signature.")
    try:
        payload = json.loads(raw or b"{}")
    except ValueError:
        raise HTTPException(status_code=400, detail="Bad payload.")
    try:
        status = await cf.handle_webhook(session, payload)
    except (cf.PaymentError, cf.PaymentsDisabled) as exc:
        # Cashfree retries non-2xx; a gateway hiccup is worth a retry
        logger.warning(f"Cashfree webhook could not confirm order: {exc}")
        raise HTTPException(status_code=502, detail="Could not confirm the order right now.")
    return {"ok": True, "status": status}
