"""Central log (Admin -> Logs): what is saved, how rows are built, and the unified, filtered timeline."""
import logging
from datetime import datetime, timedelta, timezone

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import StaticPool
from sqlmodel import SQLModel
from sqlmodel.ext.asyncio.session import AsyncSession

from app.cache import get_cache
from app.core.security import create_access_token, get_password_hash
from app.db.models.exam_activity import ExamActivityLog
from app.db.models.llm_usage import LlmUsageEvent
from app.db.models.ops import AppLog
from app.db.models.user import User, UserRole
from app.db.session import get_async_session
from app.fastapi_server import app
from app.services import app_log_service as logs

engine = create_async_engine("sqlite+aiosqlite:///:memory:", connect_args={"check_same_thread": False},
                             poolclass=StaticPool)
_state: dict = {}
NOW = datetime.now(timezone.utc)


def _record(name: str, level: int, msg: str, **extra) -> logging.LogRecord:
    record = logging.LogRecord(name, level, "file.py", 10, msg, None, None)
    for k, v in extra.items():
        setattr(record, k, v)
    return record


def test_only_warnings_errors_and_key_events_are_saved():
    assert not logs.should_save(_record("TranslationPipeline", logging.INFO, "Translating exam #4"))
    assert logs.should_save(_record("TranslationPipeline", logging.WARNING, "3 texts failed"))
    assert logs.should_save(_record("Events", logging.INFO, "Run started", app_event="TRANSLATION_RUN_STARTED"))
    # The writer's own database traffic never loops back into the log
    assert not logs.should_save(_record("sqlalchemy.engine.Engine", logging.ERROR, "boom"))
    assert not logs.should_save(_record(logs.WRITER_LOGGER, logging.ERROR, "could not save"))


def test_rows_carry_category_paper_and_a_fingerprint_without_numbers(monkeypatch):
    monkeypatch.setenv("RAILWAY_SERVICE_NAME", "worker-translation")
    row = logs.record_to_row(_record("GeminiApiTranslation", logging.WARNING,
                                     "Gemini translation attempt 2/4 failed for Exam #42", task_id="t-1"))
    assert (row["service"], row["category"], row["exam_id"], row["task_id"]) == ("worker-translation", "translation", 42, "t-1")
    other = logs.record_to_row(_record("GeminiApiTranslation", logging.WARNING,
                                       "Gemini translation attempt 3/4 failed for Exam #43"))
    assert row["fingerprint"] == other["fingerprint"]  # repeats differ only in numbers: folded into one row
    event = logs.record_to_row(_record("Events", logging.INFO, "x", app_event="TRANSLATION_RUN_STARTED",
                                       app_category="translation", app_details={"run_id": 3}))
    assert (event["level"], event["event"], event["details"]) == ("INFO", "TRANSLATION_RUN_STARTED", {"run_id": 3})
    try:
        raise ValueError("bad")
    except ValueError:
        import sys
        failed = _record("ExamTasks", logging.ERROR, "Extraction failed", exc_info=sys.exc_info())
    assert "ValueError: bad" in logs.record_to_row(failed)["traceback"]
    assert logs.record_to_row(failed)["category"] == "extraction"


def test_not_installed_under_tests():
    assert logs.install() is False


async def _session():
    async with engine.begin() as conn:
        await conn.run_sync(SQLModel.metadata.create_all)
    async with AsyncSession(engine, expire_on_commit=False) as session:
        if not _state:
            admin = User(full_name="Admin", email="admin@logs.test", role=UserRole.ADMIN, password_hash=get_password_hash("x"))
            student = User(full_name="Student", email="student@logs.test", role=UserRole.STUDENT, password_hash=get_password_hash("x"))
            session.add_all([admin, student])
            session.add_all([
                AppLog(created_at=NOW - timedelta(minutes=1), last_seen_at=NOW, level="ERROR", service="worker-translation",
                       category="translation", logger="GeminiApiTranslation", message="HTTP 402 out of credit",
                       exam_id=7, repeat_count=120, traceback="Traceback..."),
                AppLog(created_at=NOW - timedelta(minutes=5), last_seen_at=NOW, level="WARNING", service="api",
                       category="auth", logger="AuthService", message="Too many login attempts"),
                AppLog(created_at=NOW - timedelta(minutes=9), last_seen_at=NOW, level="INFO", service="api",
                       category="translation", logger="TranslationRuns", event="TRANSLATION_RUN_STARTED",
                       message="Translation run #1 started"),
                ExamActivityLog(created_at=NOW - timedelta(minutes=3), exam_id=7, exam_label="UPSC 2024", stage="translation",
                                action="TRANSLATION_FAILED", status="failed", message="Translation failed", source="system"),
                ExamActivityLog(created_at=NOW - timedelta(minutes=8), exam_id=7, exam_label="UPSC 2024", stage="upload",
                                action="PAPER_UPLOADED", status="success", message="Uploaded", source="admin",
                                actor_email="admin@logs.test"),
                LlmUsageEvent(created_at=NOW - timedelta(minutes=2), feature="translation", model="gemini-3.8-flash",
                              status="error", error="HTTP 402", exam_id=7),
                LlmUsageEvent(created_at=NOW - timedelta(minutes=4), feature="translation", model="gemini-3.8-flash",
                              status="ok", input_tokens=100, output_tokens=200, cost_inr=0.15, exam_id=7),
                AppLog(created_at=NOW - timedelta(days=3), last_seen_at=NOW, level="ERROR", service="worker",
                       category="extraction", logger="ExamTasks", message="Old extraction error"),
            ])
            await session.commit()
            _state["admin"] = (admin.id, admin.role.value)
            _state["student"] = (student.id, student.role.value)
        yield session


def _h(who: str) -> dict:
    uid, role = _state[who]
    return {"Authorization": f"Bearer {create_access_token(subject=uid, role=role)}"}


@pytest.fixture
async def client():
    app.dependency_overrides[get_async_session] = _session
    await get_cache().delete_pattern("*")
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        await c.get("/api/v1/exam-types")  # seeds
        yield c
    app.dependency_overrides.pop(get_async_session, None)


@pytest.mark.anyio
async def test_unified_timeline_and_filters(client):
    url = "/api/v1/admin/logs"
    assert (await client.get(url, headers=_h("student"))).status_code == 403

    body = (await client.get(url, headers=_h("admin"))).json()
    ids = [e["id"].split(":")[0] for e in body["entries"]]
    # newest first, all three sources; the successful AI request is hidden by default
    assert [e["message"][:20] for e in body["entries"]][:3] == ["HTTP 402 out of cred", "translation · gemini", "Translation failed"]
    assert set(ids) == {"system", "paper", "ai"} and len(body["entries"]) == 7
    first = body["entries"][0]
    assert (first["level"], first["repeat_count"], first["service"], first["exam_id"]) == ("ERROR", 120, "worker-translation", 7)

    errors = (await client.get(url, params={"level": "error"}, headers=_h("admin"))).json()["entries"]
    assert {e["level"] for e in errors} == {"ERROR"} and len(errors) == 4

    translation = (await client.get(url, params={"category": "translation"}, headers=_h("admin"))).json()["entries"]
    assert {e["category"] for e in translation} == {"translation"} and len(translation) == 4

    api_only = (await client.get(url, params={"service": "api"}, headers=_h("admin"))).json()["entries"]
    assert {e["service"] for e in api_only} == {"api"} and {e["source"] for e in api_only} == {"system"}

    papers = (await client.get(url, params={"sources": "paper", "q": "upload"}, headers=_h("admin"))).json()["entries"]
    assert [e["title"] for e in papers] == ["PAPER_UPLOADED"] and papers[0]["actor"] == "admin@logs.test"

    with_ok = (await client.get(url, params={"sources": "ai", "ai_success": "true"}, headers=_h("admin"))).json()["entries"]
    assert len(with_ok) == 2

    recent = (await client.get(url, params={"since": (NOW - timedelta(hours=1)).isoformat()}, headers=_h("admin"))).json()
    assert all("Old extraction" not in e["message"] for e in recent["entries"])

    page1 = (await client.get(url, params={"limit": 3}, headers=_h("admin"))).json()
    assert len(page1["entries"]) == 3 and page1["next_cursor"]
    page2 = (await client.get(url, params={"limit": 3, "before": page1["next_cursor"]}, headers=_h("admin"))).json()
    assert not {e["id"] for e in page1["entries"]} & {e["id"] for e in page2["entries"]}

    assert (await client.get(url, params={"sources": "nope"}, headers=_h("admin"))).status_code == 400

    summary = (await client.get(f"{url}/summary", headers=_h("admin"))).json()
    assert summary["system"]["by_level"]["ERROR"] == 120
    assert summary["paper_failures"] == 1 and summary["ai_errors"] == 1
    assert summary["services"] == ["api", "worker", "worker-translation"]
