"""Plans: one-time free questions (tests and practice, never reset), analytics open while any free question is
left, and the two paid plans (Plan 1: planner and challenges; Plan 2: also current affairs)."""
from datetime import datetime, timedelta, timezone

import pytest
from httpx import AsyncClient, ASGITransport
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import StaticPool
from sqlmodel import SQLModel, select
from sqlmodel.ext.asyncio.session import AsyncSession

from app.fastapi_server import app
from app.cache import get_cache
from app.db.session import get_async_session
from app.db.models.user import User, UserRole, StudentProfile, SubscriptionTier
from app.db.models.hierarchy import Exam
from app.db.models.question import Question, QuestionOption
from app.db.models.analytics import ExamQuestionResponse, PracticeAnswer
from app.db.models.enums import QuestionStatus, QuestionSourceType
from app.db.models.subscription import BillingInterval, SubscriptionPlan, SubscriptionStatus, UserSubscription
from app.core.security import create_access_token, get_password_hash
from app.services import free_plan

N_QUESTIONS = 25
TEST_LIMIT, PRACTICE_LIMIT = 20, 5  # the real 100 and 25, scaled down so the paper is small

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
    exam = Exam(code="FREE-PLAN-2024", name="UPSC (2024) - Set A", source_year=2024, exam_type=QuestionSourceType.PYQ,
                total_questions=N_QUESTIONS, is_active=True)
    session.add(exam)
    await session.commit()
    await session.refresh(exam)

    questions = []
    for n in range(1, N_QUESTIONS + 1):
        q = Question(exam_id=exam.id, question_number_in_paper=n, status=QuestionStatus.PUBLISHED)
        session.add(q)
        await session.commit()
        await session.refresh(q)
        right = QuestionOption(question_id=q.id, option_label="A", display_order=1, is_correct=True, closeness_score=1.0)
        wrong = QuestionOption(question_id=q.id, option_label="B", display_order=2, closeness_score=0.2)
        session.add(right)
        session.add(wrong)
        await session.commit()
        await session.refresh(right)
        await session.refresh(wrong)
        questions.append((q.id, right.id, wrong.id))

    names = ["single", "batch", "submit", "practice", "old", "report", "locked", "pro", "plan1", "plan2",
             "legacy", "expired", "free", "admin"]
    users = {}
    for name in names:
        role = UserRole.ADMIN if name == "admin" else UserRole.STUDENT
        u = User(full_name=name.title(), email=f"{name}@free.test", role=role, password_hash=get_password_hash("x"))
        session.add(u)
        await session.commit()
        await session.refresh(u)
        users[name] = (u.id, role.value)

    plans = {}
    for code, interval, meta in [
        ("PLAN1_MONTHLY", BillingInterval.MONTHLY, {"level": 1}),
        ("PLAN2_YEARLY", BillingInterval.YEARLY, {"level": 2}),
        ("OLD_PRO", BillingInterval.MONTHLY, None),  # created before the two-plan model: no level
    ]:
        plan = SubscriptionPlan(plan_code=code, name=code, price_cents=19900, billing_interval=interval, metadata_json=meta)
        session.add(plan)
        await session.commit()
        await session.refresh(plan)
        plans[code] = plan.id

    now = datetime.now(timezone.utc)
    for who, code, ends in [
        ("pro", "PLAN2_YEARLY", now + timedelta(days=300)),
        ("plan1", "PLAN1_MONTHLY", now + timedelta(days=20)),
        ("plan2", "PLAN2_YEARLY", now + timedelta(days=300)),
        ("legacy", "OLD_PRO", now + timedelta(days=20)),
        ("expired", "PLAN1_MONTHLY", now - timedelta(days=1)),  # ended; the expiry job hasn't run yet
    ]:
        session.add(StudentProfile(user_id=users[who][0], subscription_tier=SubscriptionTier.PREMIUM))
        session.add(UserSubscription(user_id=users[who][0], plan_id=plans[code], status=SubscriptionStatus.ACTIVE,
                                     current_period_end=ends))
    await session.commit()
    _state.update(exam=exam.id, questions=questions, users=users)


def _h(who: str) -> dict:
    uid, role = _state["users"][who]
    return {"Authorization": f"Bearer {create_access_token(subject=uid, role=role)}"}


@pytest.fixture(autouse=True)
def small_limits(monkeypatch):
    monkeypatch.setitem(free_plan._LIMITS, free_plan.TESTS, TEST_LIMIT)
    monkeypatch.setitem(free_plan._LIMITS, free_plan.PRACTICE, PRACTICE_LIMIT)


@pytest.fixture
async def client():
    app.dependency_overrides[get_async_session] = _override_session
    await get_cache().delete_pattern("*")
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        await c.get("/api/v1/exam-types")  # any DB-backed call triggers the seed
        yield c
    app.dependency_overrides.pop(get_async_session, None)
    await get_cache().delete_pattern("*")


async def _start(client, who: str) -> int:
    res = await client.post("/api/v1/attempts/start", json={"exam_id": _state["exam"]}, headers=_h(who))
    assert res.status_code == 201, res.text
    return int(res.json()["attempt_id"])


async def _answer(client, who: str, attempt_id: int, idx: int, wrong: bool = False):
    qid, right, bad = _state["questions"][idx]
    return await client.post(
        f"/api/v1/attempts/{attempt_id}/responses",
        json={"question_id": qid, "selected_option_id": bad if wrong else right, "time_spent_seconds": 20},
        headers=_h(who),
    )


async def _practise(client, who: str, idx: int, option: int = 1):
    q = _state["questions"][idx]
    return await client.post("/api/v1/practice/answers", json={"question_id": q[0], "selected_option_id": q[option]},
                             headers=_h(who))


async def _usage(client, who: str) -> dict:
    return (await client.get("/api/v1/users/me/free-usage", headers=_h(who))).json()


@pytest.mark.anyio
async def test_test_answers_stop_at_the_free_limit(client):
    attempt = await _start(client, "single")
    for i in range(TEST_LIMIT):
        assert (await _answer(client, "single", attempt, i)).status_code == 200
    over = await _answer(client, "single", attempt, TEST_LIMIT)
    assert over.status_code == 403
    detail = over.json()["detail"]
    assert detail["code"] == free_plan.QUOTA_CODE and detail["bucket"] == "tests"
    # changing an answer already counted is still allowed
    assert (await _answer(client, "single", attempt, 0, wrong=True)).status_code == 200
    usage = await _usage(client, "single")
    assert usage["limited"] is True and usage["plan_level"] == 0
    assert usage["tests"] == {"limit": TEST_LIMIT, "used": TEST_LIMIT, "remaining": 0}
    # the practice questions are a separate allowance
    assert usage["practice"]["remaining"] == PRACTICE_LIMIT and usage["analytics"] is True
    assert (await _practise(client, "single", 0)).status_code == 200


@pytest.mark.anyio
async def test_batch_save_drops_answers_beyond_the_limit(client):
    attempt = await _start(client, "batch")
    items = [{"question_id": q, "selected_option_id": right, "time_spent_seconds": 10} for q, right, _ in _state["questions"]]
    ack = await client.post(f"/api/v1/attempts/{attempt}/responses/batch", json={"batch_id": "b1", "responses": items}, headers=_h("batch"))
    assert ack.status_code == 200, ack.text
    assert ack.json()["daily_limit_skipped"] == N_QUESTIONS - TEST_LIMIT
    assert (await _usage(client, "batch"))["tests"]["used"] == TEST_LIMIT


@pytest.mark.anyio
async def test_submit_counts_new_answers_against_the_limit(client):
    attempt = await _start(client, "submit")
    for i in range(18):
        assert (await _answer(client, "submit", attempt, i)).status_code == 200
    final = [{"question_id": q, "selected_option_id": right} for q, right, _ in _state["questions"][18:23]]
    res = await client.post(f"/api/v1/attempts/{attempt}/submit", json={"responses": final}, headers=_h("submit"))
    assert res.status_code == 200, res.text
    assert (await _usage(client, "submit"))["tests"]["used"] == TEST_LIMIT
    async with AsyncSession(test_engine) as s:
        answered = (await s.exec(select(ExamQuestionResponse).where(
            ExamQuestionResponse.attempt_id == attempt, ExamQuestionResponse.selected_option_id.is_not(None)))).all()
    assert len(answered) == TEST_LIMIT


@pytest.mark.anyio
async def test_practice_answers_count_once_per_question_per_day(client):
    first = await _practise(client, "practice", 0)
    assert first.status_code == 200 and first.json()["counted"] is True
    again = await _practise(client, "practice", 0, option=2)
    assert again.json()["counted"] is False and again.json()["usage"]["practice"]["used"] == 1
    for i in range(1, PRACTICE_LIMIT):
        assert (await _practise(client, "practice", i)).status_code == 200
    blocked = await _practise(client, "practice", PRACTICE_LIMIT)
    assert blocked.status_code == 403
    assert blocked.json()["detail"]["code"] == free_plan.QUOTA_CODE and blocked.json()["detail"]["bucket"] == "practice"
    # an option from another question is rejected
    qs = _state["questions"]
    bad = await client.post("/api/v1/practice/answers", json={"question_id": qs[0][0], "selected_option_id": qs[1][1]}, headers=_h("practice"))
    assert bad.status_code == 422
    # the test questions are untouched
    assert (await _usage(client, "practice"))["tests"]["used"] == 0


@pytest.mark.anyio
async def test_free_questions_never_reset(client):
    uid = _state["users"]["old"][0]
    async with AsyncSession(test_engine) as s:
        for i in range(PRACTICE_LIMIT):
            s.add(PracticeAnswer(user_id=uid, question_id=_state["questions"][i][0],
                                 answered_at=datetime.now(timezone.utc) - timedelta(days=60)))
        await s.commit()
    usage = await _usage(client, "old")
    assert usage["practice"]["remaining"] == 0
    assert (await _practise(client, "old", 10)).status_code == 403


@pytest.mark.anyio
async def test_paid_plans_and_staff_are_unlimited(client):
    attempt = await _start(client, "pro")
    for i in range(N_QUESTIONS):
        assert (await _answer(client, "pro", attempt, i)).status_code == 200
    for i in range(PRACTICE_LIMIT + 2):
        assert (await _practise(client, "pro", i)).status_code == 200
    usage = await _usage(client, "pro")
    assert usage["limited"] is False and usage["tests"] is None and usage["plan_level"] == 2
    assert (await _usage(client, "plan1"))["limited"] is False
    assert (await _usage(client, "admin"))["limited"] is False


def _fake_ai(calls: list):
    from app.engine import report_ai_synthesizer

    async def fake_insight(**kwargs):
        calls.append(kwargs)
        # like the real method when the LLM is unavailable: return the rule-based insight
        return report_ai_synthesizer.ReportAISynthesizer.rule_based_insight(
            kwargs["candidate_info"], kwargs["exam_info"], kwargs["precalculated_metrics"]
        )

    return staticmethod(fake_insight)


@pytest.mark.anyio
async def test_free_student_gets_analytics_while_free_questions_are_left(client, monkeypatch):
    from app.engine import report_ai_synthesizer
    from app.engine.post_submission_pipeline import run_post_submission_pipeline

    calls = []
    monkeypatch.setattr(report_ai_synthesizer.ReportAISynthesizer, "generate_diagnostic_insight", _fake_ai(calls))

    attempt = await _start(client, "report")
    for i in range(3):
        assert (await _answer(client, "report", attempt, i, wrong=(i == 2))).status_code == 200
    assert (await client.post(f"/api/v1/attempts/{attempt}/submit", json={}, headers=_h("report"))).status_code == 200
    async with AsyncSession(test_engine, expire_on_commit=False) as s:
        await run_post_submission_pipeline(attempt, session=s)
    assert len(calls) == 1  # AI summary while free questions are left

    full = (await client.get(f"/api/v1/analytics/reports/attempts/{attempt}/json", headers=_h("report"))).json()
    assert "analysis_locked" not in full
    assert (await client.get(f"/api/v1/analytics/reports/attempts/{attempt}/exam", headers=_h("report"))).status_code == 200
    me = (await client.get("/api/v1/auth/me", headers=_h("report"))).json()
    assert me["analytics_unlocked"] is True and me["plan_level"] == 0 and me["has_full_access"] is False


@pytest.mark.anyio
async def test_analytics_locks_once_every_free_question_is_used(client, monkeypatch):
    from app.engine import report_ai_synthesizer
    from app.engine.post_submission_pipeline import run_post_submission_pipeline

    calls = []
    monkeypatch.setattr(report_ai_synthesizer.ReportAISynthesizer, "generate_diagnostic_insight", _fake_ai(calls))

    attempt = await _start(client, "locked")
    for i in range(TEST_LIMIT):
        assert (await _answer(client, "locked", attempt, i)).status_code == 200
    # tests used up, practice left: analytics still open
    assert (await _usage(client, "locked"))["analytics"] is True
    for i in range(PRACTICE_LIMIT):
        assert (await _practise(client, "locked", i)).status_code == 200
    usage = await _usage(client, "locked")
    assert usage["analytics"] is False

    assert (await client.post(f"/api/v1/attempts/{attempt}/submit", json={}, headers=_h("locked"))).status_code == 200
    async with AsyncSession(test_engine, expire_on_commit=False) as s:
        await run_post_submission_pipeline(attempt, session=s)
    assert calls == []  # analytics locked: no LLM call
    from app.engine.cumulative_analytics_aggregator import CumulativeAnalyticsAggregator
    async with AsyncSession(test_engine, expire_on_commit=False) as s:
        await CumulativeAnalyticsAggregator.compute_user_cumulative_report(s, _state["users"]["locked"][0], force_recompute=True)
    assert calls == []

    own = await client.get(f"/api/v1/analytics/reports/attempts/{attempt}/json", headers=_h("locked"))
    assert own.status_code == 200, own.text
    body = own.json()
    assert body["analysis_locked"] is True
    assert set(body) == {"analysis_locked", "metadata", "part_1_per_question_analysis", "part_2_exam_macro_scorecard"}
    assert set(body["part_2_exam_macro_scorecard"]) == {"score_summary"}

    locked = await client.get(f"/api/v1/analytics/reports/attempts/{attempt}/exam", headers=_h("locked"))
    assert locked.status_code == 403 and locked.json()["detail"]["code"] == free_plan.ANALYSIS_LOCKED_CODE
    assert (await client.get("/api/v1/analytics/users/me/aggregate-report", headers=_h("locked"))).status_code == 403
    # the per-question review stays available
    assert (await client.get(f"/api/v1/analytics/reports/attempts/{attempt}/questions", headers=_h("locked"))).status_code == 200
    assert (await client.get("/api/v1/auth/me", headers=_h("locked"))).json()["analytics_unlocked"] is False

    # staff see the full report of a free student
    admin_view = (await client.get(f"/api/v1/analytics/reports/attempts/{attempt}/json", headers=_h("admin"))).json()
    assert "analysis_locked" not in admin_view and "part_3_taxonomy_hierarchy_retention" in admin_view


@pytest.mark.anyio
async def test_plan_levels(client):
    async for session in _override_session():
        levels = {}
        for who in ("free", "plan1", "plan2", "legacy", "expired", "admin"):
            levels[who] = await free_plan.plan_level(session, await session.get(User, _state["users"][who][0]))
    assert levels == {"free": 0, "plan1": 1, "plan2": 2, "legacy": 2, "expired": 1, "admin": 2}
    me = (await client.get("/api/v1/auth/me", headers=_h("plan1"))).json()
    assert me["plan_level"] == 1 and me["has_full_access"] is True and "trial_active" not in me


@pytest.mark.anyio
async def test_feature_gates_per_plan(client):
    for who, paid, current_affairs in (("free", 403, 403), ("plan1", 200, 403), ("plan2", 200, 200), ("admin", 200, 200)):
        res = await client.get("/api/v1/challenges", headers=_h(who))
        assert res.status_code == paid, (who, res.text)
        res = await client.get("/api/v1/planner/exams", headers=_h(who))
        assert res.status_code == paid, (who, res.text)
        res = await client.get("/api/v1/current-affairs/bookmarks", headers=_h(who))
        assert res.status_code == current_affairs, (who, res.text)
        if current_affairs == 403:
            assert res.json()["detail"]["code"] == free_plan.CURRENT_AFFAIRS_LOCKED_CODE
        # the mistake notebook is open on every plan
        assert (await client.get("/api/v1/users/me/mistakes", headers=_h(who))).status_code == 200, who
    res = await client.get("/api/v1/challenges", headers=_h("free"))
    assert res.json()["detail"]["code"] == "PRO_CHALLENGES"
    res = await client.get("/api/v1/planner/exams", headers=_h("free"))
    assert res.json()["detail"]["code"] == "PRO_STUDY_PLANNER"
    # Creating a challenge is gated the same way
    res = await client.post("/api/v1/challenges", json={}, headers=_h("free"))
    assert res.status_code == 403 and res.json()["detail"]["code"] == "PRO_CHALLENGES"
