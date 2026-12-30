"""Unauthenticated current-affairs feed used by the public marketing site: headlines only (articles are Plan 2)."""
import datetime as dt

import pytest
from httpx import AsyncClient, ASGITransport
from sqlmodel import SQLModel
from sqlmodel.ext.asyncio.session import AsyncSession
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import StaticPool

from app.fastapi_server import app
from app.db.session import get_async_session
from app.db.models.current_affairs import CurrentAffair
from app.db.models.user import StudentProfile, SubscriptionTier, User, UserRole
from app.core.security import create_access_token, get_password_hash

BASE = "/api/v1/public/current-affairs"

test_engine = create_async_engine(
    "sqlite+aiosqlite:///:memory:",
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
    echo=False,
)

_state: dict = {}


async def _override_session():
    async with test_engine.begin() as conn:
        await conn.run_sync(SQLModel.metadata.create_all)
    async with AsyncSession(test_engine, expire_on_commit=False) as session:
        if not _state:
            await _seed(session)
        yield session


async def _seed(session: AsyncSession):
    student = User(email="ca-student@example.com", full_name="Student", hashed_password=get_password_hash("x"), role=UserRole.STUDENT)
    session.add(student)
    free_student = User(email="ca-free@example.com", full_name="Free", hashed_password=get_password_hash("x"), role=UserRole.STUDENT)
    session.add(free_student)
    await session.commit()
    # Premium without a level-1 plan row: counts as Plan 2 (current affairs open)
    session.add(StudentProfile(user_id=student.id, subscription_tier=SubscriptionTier.PREMIUM))
    rows = [
        CurrentAffair(title="Older economy item", content="**RBI** policy", topic="Economy", date=dt.date(2026, 9, 1)),
        CurrentAffair(title="Newer polity item", content="Bill passed", topic="Polity", date=dt.date(2026, 9, 2)),
        CurrentAffair(title="Hidden draft", content="draft", topic="Economy", is_published=False),
    ]
    session.add_all(rows)
    await session.commit()
    _state["student"] = student.id
    _state["free_student"] = free_student.id
    _state["older"], _state["newer"], _state["hidden"] = (r.id for r in rows)


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
async def client():
    app.dependency_overrides[get_async_session] = _override_session
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        await c.get(BASE)  # triggers the seed
        yield c
    app.dependency_overrides.pop(get_async_session, None)


@pytest.mark.anyio
async def test_list_is_public_published_only_and_newest_first(client):
    res = await client.get(BASE)
    assert res.status_code == 200
    body = res.json()
    assert [i["id"] for i in body["items"]] == [_state["newer"], _state["older"]]
    assert body["total"] == 2 and body["page"] == 1 and body["size"] == 20
    # Internal fields never leak to the public feed, nor the article text (headlines only)
    assert "created_by_id" not in body["items"][0] and "is_published" not in body["items"][0]
    assert "content" not in body["items"][0]


@pytest.mark.anyio
async def test_list_paginates_and_filters_by_topic(client):
    page2 = (await client.get(BASE, params={"page": 2, "size": 1})).json()
    assert [i["id"] for i in page2["items"]] == [_state["older"]] and page2["total"] == 2

    economy = (await client.get(BASE, params={"topic": "Economy"})).json()
    assert [i["id"] for i in economy["items"]] == [_state["older"]]

    assert (await client.get(BASE, params={"size": 5000})).status_code == 422


@pytest.mark.anyio
async def test_detail_is_public_and_hides_unpublished(client):
    res = await client.get(f"{BASE}/{_state['newer']}")
    assert res.status_code == 200 and res.json()["title"] == "Newer polity item"
    assert "content" not in res.json()

    assert (await client.get(f"{BASE}/{_state['hidden']}")).status_code == 404
    assert (await client.get(f"{BASE}/999999")).status_code == 404


@pytest.mark.anyio
async def test_uploaded_pdf_sections_are_public_as_headlines_but_one_liners_are_not(client):
    async with AsyncSession(test_engine, expire_on_commit=False) as session:
        rows = [
            CurrentAffair(title=f"{kind} item", content="paid text", topic="Culture", kind=kind, date=dt.date(2026, 9, 3))
            for kind in ("prelims", "mains", "one_liner")
        ]
        session.add_all(rows)
        await session.commit()
        ids = [r.id for r in rows]
    try:
        body = (await client.get(BASE, params={"topic": "Culture"})).json()
        assert [i["id"] for i in body["items"]] == ids[:2] and body["total"] == 2
        assert "paid text" not in str(body)
        detail = await client.get(f"{BASE}/{ids[0]}")
        assert detail.status_code == 200 and "content" not in detail.json()
        assert (await client.get(f"{BASE}/{ids[2]}")).status_code == 404
    finally:
        async with AsyncSession(test_engine) as session:
            for i in ids:
                await session.delete(await session.get(CurrentAffair, i))
            await session.commit()


@pytest.mark.anyio
async def test_authenticated_detail_no_longer_exposes_drafts_to_students(client):
    headers = {"Authorization": f"Bearer {create_access_token(subject=_state['student'], role='STUDENT')}"}
    res = await client.get(f"/api/v1/current-affairs/{_state['hidden']}", headers=headers)
    assert res.status_code == 404


@pytest.mark.anyio
async def test_in_app_current_affairs_are_plan_2_only(client):
    plan2 = {"Authorization": f"Bearer {create_access_token(subject=_state['student'], role='STUDENT')}"}
    free = {"Authorization": f"Bearer {create_access_token(subject=_state['free_student'], role='STUDENT')}"}
    assert (await client.get(f"/api/v1/current-affairs/{_state['newer']}", headers=plan2)).json()["content"] == "Bill passed"
    res = await client.get(f"/api/v1/current-affairs/{_state['newer']}", headers=free)
    assert res.status_code == 403 and res.json()["detail"]["code"] == "PLAN2_CURRENT_AFFAIRS"
