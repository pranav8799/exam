"""Cashfree payments: orders use the server's price, Pro is activated once per paid order, webhooks are signed."""
import base64
import hashlib
import hmac
import json

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import StaticPool
from sqlmodel import SQLModel, select
from sqlmodel.ext.asyncio.session import AsyncSession

from app.config.settings import settings
from app.core.security import create_access_token, get_password_hash
from app.db.models.payment_order import PaymentOrder
from app.db.models.subscription import BillingInterval, SubscriptionPlan, UserSubscription
from app.db.models.user import StudentProfile, SubscriptionTier, User, UserRole
from app.db.session import get_async_session
from app.fastapi_server import app
from app.services import cashfree_service as cf

test_engine = create_async_engine(
    "sqlite+aiosqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool, echo=False
)
_state: dict = {}


async def _override_session():
    async with test_engine.begin() as conn:
        await conn.run_sync(SQLModel.metadata.create_all)
    async with AsyncSession(test_engine, expire_on_commit=False) as session:
        if not _state:
            yearly = SubscriptionPlan(plan_code="PRO_YEARLY", name="Yearly", price_cents=20000, billing_interval=BillingInterval.YEARLY)
            free = SubscriptionPlan(plan_code="FREE", name="Free", price_cents=0)
            plan1 = SubscriptionPlan(plan_code="PLAN1_MONTHLY", name="Plan 1", price_cents=19900, metadata_json={"level": 1})
            plan2 = SubscriptionPlan(plan_code="PLAN2_MONTHLY", name="Plan 2", price_cents=29900, metadata_json={"level": 2})
            session.add(yearly)
            session.add(free)
            session.add(plan1)
            session.add(plan2)
            users = {}
            for name, phone in (("payer", None), ("withphone", "9876543210"), ("other", None), ("upgrader", "9876543211")):
                u = User(full_name=name.title(), email=f"{name}@pay.test", role=UserRole.STUDENT, password_hash=get_password_hash("x"), phone=phone)
                session.add(u)
                await session.commit()
                await session.refresh(u)
                users[name] = u.id
            await session.refresh(yearly)
            _state.update(users=users, yearly=yearly.id)
        yield session


def _h(who: str) -> dict:
    uid = _state["users"][who]
    return {"Authorization": f"Bearer {create_access_token(subject=str(uid), role=UserRole.STUDENT.value)}"}


class FakeCashfree:
    """Stands in for Cashfree's API: remembers orders and lets a test set their status."""

    def __init__(self):
        self.orders: dict = {}
        self.calls: list = []

    async def __call__(self, method, path, json=None):
        self.calls.append((method, path, json))
        if method == "POST" and path == "/orders":
            self.orders[json["order_id"]] = {"order_status": "ACTIVE", "order_amount": json["order_amount"]}
            return {"order_id": json["order_id"], "cf_order_id": "cf_1", "payment_session_id": "session_abc", "order_status": "ACTIVE"}
        order_id = path.rsplit("/", 1)[-1]
        return {"order_id": order_id, **self.orders[order_id]}


@pytest.fixture
async def client(monkeypatch):
    app.dependency_overrides[get_async_session] = _override_session
    fake = FakeCashfree()
    monkeypatch.setattr(cf, "_cashfree", fake)
    monkeypatch.setattr(settings, "CASHFREE_APP_ID", "TEST_APP")
    monkeypatch.setattr(settings, "CASHFREE_SECRET_KEY", "TEST_SECRET")
    await _session()  # seed plans and users before tests build auth headers
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        c.fake = fake
        yield c
    app.dependency_overrides.pop(get_async_session, None)


async def _session():
    async for s in _override_session():
        return s


@pytest.mark.anyio
async def test_payments_off_without_keys(client, monkeypatch):
    monkeypatch.setattr(settings, "CASHFREE_SECRET_KEY", "")
    assert (await client.get("/api/v1/payments/cashfree/config")).json()["enabled"] is False
    r = await client.post("/api/v1/payments/cashfree/orders", json={"plan_code": "PRO_YEARLY", "phone": "9876543210"}, headers=_h("payer"))
    assert r.status_code == 503


@pytest.mark.anyio
async def test_order_needs_phone_and_paid_plan(client):
    r = await client.post("/api/v1/payments/cashfree/orders", json={"plan_code": "PRO_YEARLY"}, headers=_h("payer"))
    assert r.status_code == 400 and "mobile" in r.json()["detail"]
    r = await client.post("/api/v1/payments/cashfree/orders", json={"plan_code": "PRO_YEARLY", "phone": "12345"}, headers=_h("payer"))
    assert r.status_code == 400
    r = await client.post("/api/v1/payments/cashfree/orders", json={"plan_code": "FREE", "phone": "9876543210"}, headers=_h("payer"))
    assert r.status_code == 400


@pytest.mark.anyio
async def test_pay_once_activates_pro_once(client):
    r = await client.post(
        "/api/v1/payments/cashfree/orders",
        json={"plan_code": "PRO_YEARLY", "phone": "+91 98765-43210"},
        headers={**_h("payer"), "Origin": "http://localhost:3000"},
    )
    assert r.status_code == 200, r.text
    body = r.json()
    order_id = body["order_id"]
    assert body["payment_session_id"] == "session_abc" and body["amount"] == "200.00"
    sent = client.fake.calls[0][2]
    assert sent["order_amount"] == 200.0  # price from the plan, not the browser
    assert sent["customer_details"]["customer_phone"] == "9876543210"
    assert sent["order_meta"]["return_url"] == f"http://localhost:3000/billing?order_id={order_id}"

    # Not paid yet
    r = await client.get(f"/api/v1/payments/cashfree/orders/{order_id}", headers=_h("payer"))
    assert r.json()["status"] == "CREATED"

    client.fake.orders[order_id]["order_status"] = "PAID"
    for _ in range(2):  # a refresh must not create a second subscription
        r = await client.get(f"/api/v1/payments/cashfree/orders/{order_id}", headers=_h("payer"))
        assert r.json()["status"] == "PAID"

    s = await _session()
    uid = _state["users"]["payer"]
    subs = (await s.exec(select(UserSubscription).where(UserSubscription.user_id == uid))).all()
    assert len(subs) == 1
    assert (subs[0].current_period_end - subs[0].current_period_start).days == 365
    assert subs[0].payment_gateway == "CASHFREE" and subs[0].gateway_subscription_id == order_id
    prof = (await s.exec(select(StudentProfile).where(StudentProfile.user_id == uid))).first()
    assert prof.subscription_tier == SubscriptionTier.PREMIUM
    assert (await s.get(User, uid)).phone == "9876543210"  # saved for next time

    # Someone else can't read or confirm this order
    r = await client.get(f"/api/v1/payments/cashfree/orders/{order_id}", headers=_h("other"))
    assert r.status_code == 404


@pytest.mark.anyio
async def test_wrong_amount_is_not_activated(client):
    r = await client.post("/api/v1/payments/cashfree/orders", json={"plan_code": "PRO_YEARLY"}, headers=_h("withphone"))
    order_id = r.json()["order_id"]
    client.fake.orders[order_id].update(order_status="PAID", order_amount=1.0)
    r = await client.get(f"/api/v1/payments/cashfree/orders/{order_id}", headers=_h("withphone"))
    assert r.json()["status"] == "FAILED"
    s = await _session()
    uid = _state["users"]["withphone"]
    assert not (await s.exec(select(UserSubscription).where(UserSubscription.user_id == uid))).all()


def _signed(body: dict, secret: str = "TEST_SECRET"):
    raw = json.dumps(body).encode()
    ts = "1700000000"
    sig = base64.b64encode(hmac.new(secret.encode(), ts.encode() + raw, hashlib.sha256).digest()).decode()
    return raw, {"x-webhook-timestamp": ts, "x-webhook-signature": sig, "Content-Type": "application/json"}


@pytest.mark.anyio
async def test_webhook_needs_valid_signature_and_confirms_with_cashfree(client):
    r = await client.post("/api/v1/payments/cashfree/orders", json={"plan_code": "PRO_YEARLY", "phone": "9123456789"}, headers=_h("other"))
    order_id = r.json()["order_id"]
    payload = {"type": "PAYMENT_SUCCESS_WEBHOOK", "data": {"order": {"order_id": order_id}}}

    raw, headers = _signed(payload, secret="WRONG")
    assert (await client.post("/api/v1/payments/cashfree/webhook", content=raw, headers=headers)).status_code == 401

    # A signed webhook still only activates when Cashfree itself says PAID
    raw, headers = _signed(payload)
    r = await client.post("/api/v1/payments/cashfree/webhook", content=raw, headers=headers)
    assert r.status_code == 200 and r.json()["status"] == "CREATED"

    client.fake.orders[order_id]["order_status"] = "PAID"
    r = await client.post("/api/v1/payments/cashfree/webhook", content=raw, headers=headers)
    assert r.json()["status"] == "PAID"
    s = await _session()
    order = (await s.exec(select(PaymentOrder).where(PaymentOrder.order_id == order_id))).first()
    assert order.subscription_id is not None


async def _pay(client, who: str, plan_code: str) -> None:
    r = await client.post("/api/v1/payments/cashfree/orders", json={"plan_code": plan_code}, headers=_h(who))
    assert r.status_code == 200, r.text
    order_id = r.json()["order_id"]
    client.fake.orders[order_id]["order_status"] = "PAID"
    assert (await client.get(f"/api/v1/payments/cashfree/orders/{order_id}", headers=_h(who))).json()["status"] == "PAID"


@pytest.mark.anyio
async def test_upgrade_to_plan_2_starts_now_and_renewals_queue(client):
    from datetime import datetime, timezone
    from app.services import free_plan

    def aware(d):
        return d if d.tzinfo else d.replace(tzinfo=timezone.utc)

    uid = _state["users"]["upgrader"]
    await _pay(client, "upgrader", "PLAN1_MONTHLY")
    assert (await client.get("/api/v1/auth/me", headers=_h("upgrader"))).json()["plan_level"] == 1
    await _pay(client, "upgrader", "PLAN2_MONTHLY")  # upgrade: starts now, not after Plan 1 ends
    assert (await client.get("/api/v1/auth/me", headers=_h("upgrader"))).json()["plan_level"] == 2
    await _pay(client, "upgrader", "PLAN2_MONTHLY")  # renewal: queued after the current period

    s = await _session()
    subs = (await s.exec(select(UserSubscription).where(UserSubscription.user_id == uid)
                         .order_by(UserSubscription.id))).all()
    first, upgrade, renewal = subs
    now = datetime.now(timezone.utc)
    assert (aware(upgrade.current_period_start) - now).total_seconds() < 60
    assert aware(renewal.current_period_start) >= aware(upgrade.current_period_end)
    assert await free_plan.plan_level(s, await s.get(User, uid)) == 2
