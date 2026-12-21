"""Admin Translations view: coverage per exam and language, and starting the translation jobs."""
import pytest
from httpx import AsyncClient, ASGITransport
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import StaticPool
from sqlmodel import SQLModel
from sqlmodel.ext.asyncio.session import AsyncSession

from app.fastapi_server import app
from app.cache import get_cache
from app.db.session import get_async_session
from app.db.models.user import User, UserRole
from app.db.models.hierarchy import Exam
from app.db.models.question import Question, QuestionOption, OptionTranslation, QuestionTranslation
from app.db.models.explanation import QuestionExplanation
from app.db.models.pipeline_run import PipelineRun
from app.db.models.enums import QuestionStatus, QuestionSourceType, LanguageCode as L
from app.core.security import create_access_token, get_password_hash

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


async def _add(session, obj):
    session.add(obj)
    await session.commit()
    await session.refresh(obj)
    return obj


async def _seed(session: AsyncSession):
    exam = await _add(session, Exam(code="COV-2024", name="UPSC 2024", source_year=2024,
                                    exam_type=QuestionSourceType.PYQ, total_questions=2, is_active=True))
    done = await _add(session, Exam(code="COV-DONE", name="MPSC 2023", source_year=2023,
                                    exam_type=QuestionSourceType.PYQ, total_questions=1, is_active=True))
    dyn = await _add(session, Exam(code="DYN_1_123_abc", name="Subject-wise", is_active=True))

    q1 = await _add(session, Question(exam_id=exam.id, question_number_in_paper=1, status=QuestionStatus.PUBLISHED))
    q2 = await _add(session, Question(exam_id=exam.id, question_number_in_paper=2, status=QuestionStatus.PUBLISHED))
    rejected = await _add(session, Question(exam_id=exam.id, question_number_in_paper=3, status=QuestionStatus.REJECTED))
    qd = await _add(session, Question(exam_id=done.id, question_number_in_paper=1, status=QuestionStatus.PUBLISHED))
    await _add(session, Question(exam_id=dyn.id, question_number_in_paper=1, status=QuestionStatus.PUBLISHED))

    o1 = await _add(session, QuestionOption(question_id=q1.id, option_label="A", display_order=1, is_correct=True))
    o2 = await _add(session, QuestionOption(question_id=q1.id, option_label="B", display_order=2))
    o3 = await _add(session, QuestionOption(question_id=q1.id, option_label="C", display_order=3))
    od = await _add(session, QuestionOption(question_id=qd.id, option_label="A", display_order=1, is_correct=True))
    session.add_all([
        QuestionTranslation(question_id=q1.id, language=L.ENGLISH, question_text="River?"),
        QuestionTranslation(question_id=q2.id, language=L.ENGLISH, question_text="Mountain?"),
        QuestionTranslation(question_id=rejected.id, language=L.ENGLISH, question_text="Rejected?"),
        QuestionTranslation(question_id=q1.id, language=L.HINDI, question_text="नदी?"),
        # A Hindi row identical to the English is a failed translation: not counted
        QuestionTranslation(question_id=q2.id, language=L.HINDI, question_text="Mountain?"),
        QuestionTranslation(question_id=q1.id, language=L.MARATHI, question_text="नदी?"),
        OptionTranslation(option_id=o1.id, language=L.ENGLISH, option_text="Ganga"),
        OptionTranslation(option_id=o2.id, language=L.ENGLISH, option_text="Yamuna", distractor_analysis="Tempting."),
        OptionTranslation(option_id=o1.id, language=L.HINDI, option_text="गंगा"),
        OptionTranslation(option_id=o2.id, language=L.HINDI, option_text="यमुना", distractor_analysis="आकर्षक।"),
        # A year stays the same in Hindi: identical, but translated
        OptionTranslation(option_id=o3.id, language=L.ENGLISH, option_text="1950"),
        OptionTranslation(option_id=o3.id, language=L.HINDI, option_text="1950"),
        QuestionExplanation(question_id=q1.id, language=L.ENGLISH, detailed_solution="Ganga."),
        QuestionExplanation(question_id=q2.id, language=L.ENGLISH, detailed_solution="Everest."),
        QuestionExplanation(question_id=q1.id, language=L.HINDI, detailed_solution="गंगा।"),
        # A fully translated exam
        QuestionTranslation(question_id=qd.id, language=L.ENGLISH, question_text="Capital?"),
        QuestionTranslation(question_id=qd.id, language=L.HINDI, question_text="राजधानी?"),
        QuestionTranslation(question_id=qd.id, language=L.MARATHI, question_text="राजधानी?"),
        OptionTranslation(option_id=od.id, language=L.ENGLISH, option_text="Mumbai"),
        OptionTranslation(option_id=od.id, language=L.HINDI, option_text="मुंबई"),
        OptionTranslation(option_id=od.id, language=L.MARATHI, option_text="मुंबई"),
        PipelineRun(exam_id=done.id, pipeline_type="QUESTION_TRANSLATION", status="COMPLETED",
                    current_step="ALL_22_LANGUAGES_TRANSLATED", progress_percent=100.0),
    ])
    await session.commit()
    users = {}
    for name, role in (("admin", UserRole.ADMIN), ("student", UserRole.STUDENT)):
        u = await _add(session, User(full_name=name.title(), email=f"{name}@cov.test", role=role,
                                     password_hash=get_password_hash("x")))
        users[name] = (u.id, role.value)
    _state.update(exam=exam.id, done=done.id, users=users)


def _h(who: str) -> dict:
    uid, role = _state["users"][who]
    return {"Authorization": f"Bearer {create_access_token(subject=uid, role=role)}"}


@pytest.fixture
async def client(monkeypatch):
    app.dependency_overrides[get_async_session] = _override_session
    await get_cache().delete_pattern("*")
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        await c.get("/api/v1/exam-types")  # any DB-backed call triggers the seed
        yield c
    app.dependency_overrides.pop(get_async_session, None)
    await get_cache().delete_pattern("*")


@pytest.mark.anyio
async def test_coverage_per_exam_and_language(client):
    assert (await client.get("/api/v1/admin/translations", headers=_h("student"))).status_code == 403
    res = await client.get("/api/v1/admin/translations", headers=_h("admin"))
    assert res.status_code == 200, res.text
    body = res.json()
    assert [l["code"] for l in body["languages"]] == ["en", "hi", "mr"]
    # Subject-wise (DYN_) tests aren't papers; rejected questions don't count
    assert [e["exam_id"] for e in body["exams"]] == [_state["exam"], _state["done"]]  # most missing first

    exam = body["exams"][0]
    assert (exam["questions"], exam["options"]) == (2, 3)
    assert exam["by_language"] == {
        "en": {"questions": 2, "options": 3, "explanations": 2, "analyses": 1},
        # q2's Hindi row is an English copy (not counted); "1950" is the same in Hindi (counted)
        "hi": {"questions": 1, "options": 3, "explanations": 1, "analyses": 1},
        "mr": {"questions": 1, "options": 0, "explanations": 0, "analyses": 0},
    }
    # hi: 1 question + 1 explanation; mr: 1 question + 3 options + 2 explanations + 1 analysis
    assert exam["missing"] == 9
    assert exam["translation_run"] is None

    done = body["exams"][1]
    assert done["missing"] == 0
    assert done["translation_run"]["status"] == "COMPLETED"
    assert body["totals"]["questions"] == 3 and body["totals"]["missing"] == 9
    assert body["totals"]["by_language"]["hi"]["questions"] == 2


@pytest.mark.anyio
async def test_tracker_and_estimate(client):
    base = "/api/v1/admin/translations"
    body = (await client.get(base, headers=_h("admin"))).json()
    exam = next(e for e in body["exams"] if e["exam_id"] == _state["exam"])
    # What a run would translate matches the coverage gap: hi = q2 (an English copy) + q2's explanation;
    # mr = q2 + 3 options + 2 explanations + 1 analysis
    assert exam["remaining_items"] == 9
    assert {k: v["items"] for k, v in exam["remaining"]["hi"].items()} == {"questions": 1, "explanations": 1}
    assert {k: v["items"] for k, v in exam["remaining"]["mr"].items()} == {
        "questions": 1, "options": 3, "explanations": 2, "analyses": 1}
    assert exam["remaining"]["hi"]["questions"]["chars"] == len("Mountain?")
    assert exam["estimate_inr"] > 0
    done = next(e for e in body["exams"] if e["exam_id"] == _state["done"])
    assert (done["remaining_items"], done["estimate_inr"]) == (0, 0.0)

    funnel = body["funnel"]
    assert (funnel["papers"], funnel["papers_with_questions"], funnel["questions"]) == (2, 2, 3)
    assert (funnel["papers_fully_translated"], funnel["papers_partly_translated"], funnel["papers_not_translated"]) == (1, 1, 0)
    est = body["estimate"]
    assert est["all"]["items"] == 9 and est["questions"]["items"] == 5 and est["explanations"]["items"] == 4
    assert est["all"]["inr_low"] < est["all"]["inr"] < est["all"]["inr_high"]
    assert body["spend"]["all_time"] == {"inr": 0.0, "requests": 0}
    assert body["active_run"] is None and body["recent_runs"] == []

    res = await client.post(f"{base}/estimate", json={"languages": ["hi"], "parts": "questions"}, headers=_h("admin"))
    assert res.status_code == 200 and (res.json()["items"], res.json()["exam_ids"]) == (1, [_state["exam"]])
    res = await client.post(f"{base}/estimate", json={"exam_ids": [_state["done"]]}, headers=_h("admin"))
    assert (res.json()["items"], res.json()["inr"]) == (0, 0.0)
    assert (await client.post(f"{base}/estimate", json={}, headers=_h("student"))).status_code == 403


@pytest.mark.anyio
async def test_translation_runs(client, monkeypatch):
    from app.config.settings import settings
    from app.services import translation_backfill_service as backfill
    from app.services.gemini_api_translation_service import TranslationAborted
    from app.services.translation_service import QuestionTranslationService

    base = "/api/v1/admin/translations"
    monkeypatch.setattr(settings, "ENABLE_TRANSLATION_PIPELINE", True)
    monkeypatch.setattr(settings, "GEMINI_API_KEY", "test-key")
    monkeypatch.setattr("app.db.session.async_session_factory", lambda: AsyncSession(test_engine, expire_on_commit=False))
    dispatched = []
    monkeypatch.setattr("app.routers.translations._dispatch", lambda run_id: dispatched.append(run_id) or "api")

    class FakeTranslator:
        should_stop = None

        def __init__(self):
            self.spent_usd, self.requests_ok, self.requests_failed = 0.0, 0, 0

    behaviour = {"spend": 0.01, "fail": None}
    calls = []

    async def fake_translate_exam(self, exam_id, target_languages=None, task_id=None,
                                  include_questions=True, include_explanations=True, **kwargs):
        calls.append((exam_id, tuple(target_languages), include_questions, include_explanations))
        if behaviour["fail"]:
            raise TranslationAborted(*behaviour["fail"])
        self.translator.spent_usd += behaviour["spend"]
        self.translator.requests_ok += 2
        reason = await self.translator.should_stop()  # what the real translator does before each request
        if reason:
            raise TranslationAborted(*reason)
        return {"translations_added": 5, "explanations_added": 3, "analyses_added": 1}

    monkeypatch.setattr(QuestionTranslationService, "translate_exam", fake_translate_exam)
    runner = backfill.TranslationRunner(translator_factory=FakeTranslator)
    rate = settings.LLM_USD_TO_INR

    assert (await client.post(f"{base}/runs", json={}, headers=_h("student"))).status_code == 403
    assert (await client.post(f"{base}/runs", json={"exam_ids": [999999]}, headers=_h("admin"))).status_code == 404

    # 1. A run over everything left, with a cap
    res = await client.post(f"{base}/runs", json={"budget_inr": 500}, headers=_h("admin"))
    assert res.status_code == 202, res.text
    run = res.json()
    assert run["status"] == "queued" and dispatched == [run["id"]]
    assert run["progress"]["exam_ids"] == [_state["exam"]]  # the finished paper is skipped
    assert run["estimate"]["items"] == 9 and run["options"]["languages"] == ["hi", "mr"]
    assert run["triggered_by_email"] == "admin@cov.test"
    # One at a time
    busy = await client.post(f"{base}/runs", json={}, headers=_h("admin"))
    assert busy.status_code == 409 and busy.json()["detail"]["run_id"] == run["id"]

    finished = await runner.execute(run["id"])
    assert finished.status == "succeeded"
    assert calls == [(_state["exam"], ("hi", "mr"), True, True)]
    assert finished.summary["texts_added"] == 5 and finished.summary["papers_done"] == 1
    assert finished.summary["spent_inr"] == round(0.01 * rate, 2)
    listed = (await client.get(f"{base}/runs", headers=_h("admin"))).json()
    assert listed[0]["id"] == run["id"] and listed[0]["status"] == "succeeded"

    # 2. Out of credit: the run ends as failed with the reason, nothing is retried
    behaviour["fail"] = ("out_of_credit", "Gemini says the account is out of credit (billing).")
    run2 = (await client.post(f"{base}/runs", json={"parts": "questions", "languages": ["hi"]}, headers=_h("admin"))).json()
    assert run2["options"]["parts"] == "questions"
    out = await runner.execute(run2["id"])
    assert (out.status, out.error_code) == ("failed", "out_of_credit")
    assert calls[-1] == (_state["exam"], ("hi",), True, False)

    # 3. The spending cap stops the run
    behaviour.update(fail=None, spend=10.0)
    run3 = (await client.post(f"{base}/runs", json={"budget_inr": 1}, headers=_h("admin"))).json()
    capped = await runner.execute(run3["id"])
    assert (capped.status, capped.error_code) == ("stopped", "budget")
    assert "Spending cap" in capped.error_message

    # 4. Stop before it starts
    run4 = (await client.post(f"{base}/runs", json={}, headers=_h("admin"))).json()
    stopped = (await client.post(f"{base}/runs/{run4['id']}/stop", headers=_h("admin"))).json()
    assert stopped["status"] == "stopped" and stopped["stop_requested"] is True
    assert (await runner.execute(run4["id"])).status == "stopped"  # a stopped run is never executed
    body = (await client.get(base, headers=_h("admin"))).json()
    assert body["active_run"] is None and len(body["recent_runs"]) == 4

    # Switched off: no run can start
    monkeypatch.setattr(settings, "ENABLE_TRANSLATION_PIPELINE", False)
    assert (await client.post(f"{base}/runs", json={}, headers=_h("admin"))).status_code == 400
