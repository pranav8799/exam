"""Free trial after sign-up: every Pro feature for the days an admin sets, then the free plan again.
Also: the study planner and challenges are Pro features (Premium or trial), and admins set the trial length."""
from datetime import datetime, timedelta, timezone

import pytest
from httpx import AsyncClient, ASGITransport
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import StaticPool
from sqlmodel import SQLModel
from sqlmodel.ext.asyncio.session import AsyncSession

from app.fastapi_server import app
from app.cache import get_cache
from app.db.session import get_async_session
from app.db.models.user import User, UserRole, StudentProfile, SubscriptionTier
from app.core.security import create_access_token, get_password_hash
from app.services import free_plan
from app.services.site_settings_service import SiteSettingsService

test_engine = create_async_engine(
    "sqlite+aiosqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool, echo=False,
)
_state: dict = {}
TRIAL_DAYS = 7


async def _override_session():
    async with test_engine.begin() as conn:
        await conn.run_sync(SQLModel.metadata.create_all)
    async with AsyncSession(test_engine, expire_on_commit=False) as session:
        if not _state:
            await _seed(session)
        yield session


async def _seed(session: AsyncSession):
    now = datetime.now(timezone.utc)
    users = {}
    for name, role, age_days in [
        ("new", UserRole.STUDENT, 1),        # in the trial
        ("old", UserRole.STUDENT, 30),       # trial over, free plan
        ("pro", UserRole.STUDENT, 30),       # Premium
        ("admin", UserRole.ADMIN, 30),
    ]:
        u = User(full_name=name.title(), email=f"{name}@trial.test", role=role, password_hash=get_password_hash("x"),
                 created_at=now - timedelta(days=age_days))
        session.add(u)
        await session.commit()
        await session.refresh(u)
        users[name] = (u.id, role.value)
    session.add(StudentProfile(user_id=users["pro"][0], subscription_tier=SubscriptionTier.PREMIUM))
    await session.commit()
    _state["users"] = users


def _h(who: str) -> dict:
    uid, role = _state["users"][who]
    return {"Authorization": f"Bearer {create_access_token(uid, role)}"}


# The real setting (conftest turns the trial off for every test by patching this)
REAL_GET_TRIAL_DAYS = SiteSettingsService.get_free_trial_days


@pytest.fixture
def trial_days(monkeypatch):
    """The admin setting as tests see it; change days["n"] to change it."""
    days = {"n": TRIAL_DAYS}

    async def get(self) -> int:
        return days["n"]

    monkeypatch.setattr(SiteSettingsService, "get_free_trial_days", get)
    return days


@pytest.fixture
async def client():
    app.dependency_overrides[get_async_session] = _override_session
    await get_cache().clear()
    async for _ in _override_session():  # seeds the users before tests build their tokens
        break
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        yield ac
    app.dependency_overrides.clear()


async def _user(who: str) -> User:
    async for session in _override_session():
        return await session.get(User, _state["users"][who][0])


@pytest.mark.anyio
async def test_trial_info_and_limits(client, trial_days):
    new, old, pro, admin = [await _user(w) for w in ("new", "old", "pro", "admin")]
    async for session in _override_session():
        info = await free_plan.trial_info(session, new)
        assert info["active"] and info["days"] == TRIAL_DAYS and info["days_remaining"] == TRIAL_DAYS - 1
        assert not (await free_plan.trial_info(session, old))["active"]
        assert not await free_plan.is_limited(session, new)   # trial: full access
        assert await free_plan.is_limited(session, old)       # trial over: free plan
        assert not await free_plan.is_limited(session, pro)
        assert not await free_plan.is_limited(session, admin)
        # created_at as the auth cache may return it (ISO string)
        new.created_at = new.created_at.isoformat()
        assert (await free_plan.trial_info(session, new))["active"]
        trial_days["n"] = 0  # admin turned the trial off
        new.created_at = datetime.now(timezone.utc)
        assert await free_plan.is_limited(session, new)


@pytest.mark.anyio
async def test_me_reports_trial(client, trial_days):
    me = (await client.get("/api/v1/auth/me", headers=_h("new"))).json()
    assert me["has_full_access"] is True and me["trial_active"] is True and me["trial_days_remaining"] == TRIAL_DAYS - 1
    me = (await client.get("/api/v1/auth/me", headers=_h("old"))).json()
    assert me["has_full_access"] is False and me["trial_active"] is False
    me = (await client.get("/api/v1/auth/me", headers=_h("pro"))).json()
    assert me["has_full_access"] is True


@pytest.mark.anyio
async def test_planner_and_challenges_are_pro(client, trial_days):
    for who, expected in (("new", 200), ("pro", 200), ("old", 403)):
        res = await client.get("/api/v1/challenges", headers=_h(who))
        assert res.status_code == expected, (who, res.text)
        if expected == 403:
            assert res.json()["detail"]["code"] == "PRO_CHALLENGES"
        res = await client.get("/api/v1/planner/exams", headers=_h(who))
        assert res.status_code == expected, (who, res.text)
        if expected == 403:
            assert res.json()["detail"]["code"] == "PRO_STUDY_PLANNER"
    # Creating a challenge is gated the same way
    res = await client.post("/api/v1/challenges", json={}, headers=_h("old"))
    assert res.status_code == 403 and res.json()["detail"]["code"] == "PRO_CHALLENGES"


@pytest.mark.anyio
async def test_admin_sets_trial_days(monkeypatch, client):
    monkeypatch.setattr(SiteSettingsService, "get_free_trial_days", REAL_GET_TRIAL_DAYS)
    res = await client.get("/api/v1/site-settings/free-trial", headers=_h("admin"))
    assert res.status_code == 200 and res.json()["free_trial_days"] == 7 and res.json()["max_days"] == 90
    assert (await client.put("/api/v1/site-settings/free-trial", json={"free_trial_days": 91}, headers=_h("admin"))).status_code == 422
    res = await client.put("/api/v1/site-settings/free-trial", json={"free_trial_days": 14}, headers=_h("admin"))
    assert res.status_code == 200 and res.json()["free_trial_days"] == 14
    assert (await client.get("/api/v1/site-settings/free-trial", headers=_h("admin"))).json()["free_trial_days"] == 14
    assert (await client.get("/api/v1/site-settings/free-trial", headers=_h("new"))).status_code == 403
