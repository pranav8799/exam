"""The test report students download as a PDF: what it says, and who may download it."""
from datetime import datetime, timezone

import pypdfium2
import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import StaticPool
from sqlmodel import SQLModel
from sqlmodel.ext.asyncio.session import AsyncSession

from app.core.security import create_access_token, get_password_hash
from app.db.models.analytics import ExamAttempt, ExamAttemptReport
from app.db.models.enums import AttemptStatus, QuestionSourceType, QuestionStatus
from app.db.models.hierarchy import Exam
from app.db.models.question import Question
from app.db.models.user import User, UserRole
from app.db.session import get_async_session
from app.fastapi_server import app
from app.formatters.report_pdf_formatter import format_report_to_pdf
from app.services import free_plan


def _text(pdf: bytes) -> str:
    doc = pypdfium2.PdfDocument(pdf)
    text = "\n".join(page.get_textpage().get_text_range() for page in doc)
    doc.close()
    return text.replace("\r\n", "\n")


def _q(n, subject, result, **extra):
    attempted = result != "skipped"
    return {
        "question_id": str(n), "question_number": n, "subject": subject, "subtopic": f"Topic {n}", "difficulty": "MEDIUM",
        "is_attempted": attempted, "is_correct": result == "correct", "correct_option": "A",
        "user_selected_option": {"correct": "A", "wrong": "B", "skipped": "Unattempted"}[result],
        "marks_awarded": {"correct": 2.0, "wrong": -0.67, "skipped": 0.0}[result], **extra,
    }


def _report(questions, score, out_of):
    return {"part_1_per_question_analysis": questions,
            "part_2_exam_macro_scorecard": {"score_summary": {"total_score": score, "max_score": out_of}}}


THIRD = 2 / 3


def test_report_shows_score_subjects_and_what_to_fix():
    qs = [_q(1, "Polity", "correct"), _q(2, "Polity", "correct"), _q(3, "Polity", "correct"),
          _q(4, "Geography", "wrong", difficulty="EASY"), _q(5, "Geography", "wrong"), _q(6, "Geography", "wrong"),
          _q(7, "Economy", "skipped", difficulty="HARD")]
    text = _text(format_report_to_pdf(_report(qs, 4.0, 14.0), "UPSC (2025)", "Asha", datetime(2026, 12, 27, tzinfo=timezone.utc),
                                      {n: (2.0, THIRD) for n in range(1, 8)}))
    assert "UPSC (2025): Test Report" in text and "Asha" in text and "27 Dec 2026" in text
    assert "4 / 14 50% 6 / 7 3 3 1" in text
    assert "Correct answers earned 6 marks and negatives took 2" in text
    assert "Geography 3 3 0 3 0% -2.0" in text  # three times -2/3, not three times -0.67
    assert "Polity 3 3 3 0 100% 6.0" in text
    assert "Economy 1 0 0 0 – 0.0" in text
    assert "Strongest subject: Polity" in text
    assert "1. Geography (3 wrong). Revise: Topic 4, Topic 5, Topic 6." in text
    assert "Day 1 Read Geography weak topics" in text and "Day 7 Take one full timed paper" in text
    assert "7 Economy Topic 7 Tough – A Skipped" in text
    # Untagged papers get no empty tag tables, and unrecorded confidence no table
    assert "By approach" not in text and "How sure you were" not in text


def test_tags_confidence_and_text_the_font_cannot_print():
    qs = [_q(1, "Art & Culture", "correct", question_nature="Static - Basic", question_approach="Factual", confidence_level="SURE"),
          _q(2, "Art & Culture", "wrong", question_nature="Static – Basic", question_approach="Factual", confidence_level="GUESS",
             core_concept_tag="CO₂ <b>levels</b> (Kyōto")]
    text = _text(format_report_to_pdf(_report(qs, 1.33, 4.0), "Paper", "आशा"))
    assert "Static – Basic 2 2 1 1 50%" in text  # two spellings of one tag are one row
    assert "Factual 2 2 1 1" in text and "Sure 1 1 1 0 100%" in text and "Guess 1 1 0 1 0%" in text
    assert "CO2 <b>levels</b>" in text and "(Ky" not in text
    assert "Name:" not in text


def test_nothing_answered_and_no_questions():
    text = _text(format_report_to_pdf(_report([_q(1, "Polity", "skipped")], 0.0, 2.0), "Paper"))
    assert "You didn't answer any question in this test." in text and "0 / 2 – 0 / 1 0 0 1" in text
    with pytest.raises(ValueError):
        format_report_to_pdf({}, "Paper")


engine = create_async_engine("sqlite+aiosqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)


async def _session():
    async with AsyncSession(engine, expire_on_commit=False) as session:
        yield session


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.mark.anyio
async def test_only_the_student_can_download_a_finished_test(monkeypatch):
    async with engine.begin() as conn:
        await conn.run_sync(SQLModel.metadata.create_all)
    async with AsyncSession(engine, expire_on_commit=False) as s:
        # Ids no other test file uses: signed-in users are cached by id, and that cache outlives each file's database
        users = [User(id=i, full_name=n, email=f"{n}@pdf.test", role=UserRole.STUDENT, password_hash=get_password_hash("x"))
                 for i, n in ((880001, "owner"), (880002, "other"))]
        exam = Exam(code="PDF-1", name="UPSC (2025) - Set A", source_year=2025, exam_type=QuestionSourceType.PYQ, total_questions=1, is_active=True)
        s.add_all([*users, exam])
        await s.commit()
        q = Question(exam_id=exam.id, question_number_in_paper=1, status=QuestionStatus.PUBLISHED, core_concept_raw="Lokpal")
        done = ExamAttempt(user_id=users[0].id, exam_id=exam.id, status=AttemptStatus.EVALUATED, submitted_at=datetime.now(timezone.utc))
        running = ExamAttempt(user_id=users[0].id, exam_id=exam.id, status=AttemptStatus.IN_PROGRESS)
        s.add_all([q, done, running])
        await s.commit()
        report = _report([_q(1, "Polity", "correct", question_id=str(q.id))], 2.0, 2.0)
        s.add(ExamAttemptReport(attempt_id=done.id, user_id=users[0].id, exam_id=exam.id, full_report_json=report))
        await s.commit()
        ids, tokens = (done.id, running.id), [create_access_token(subject=str(u.id), role=u.role.value) for u in users]

    previous = app.dependency_overrides.get(get_async_session)
    app.dependency_overrides[get_async_session] = _session
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            async def get(attempt, token):
                return await client.get(f"/api/v1/analytics/reports/attempts/{attempt}/pdf", headers={"Authorization": f"Bearer {tokens[token]}"})

            ok = await get(ids[0], 0)
            assert ok.status_code == 200, ok.text
            assert ok.headers["content-type"] == "application/pdf"
            assert 'filename="UPSC-2025-Set-A-report.pdf"' in ok.headers["content-disposition"]
            assert "Lokpal" in _text(ok.content)

            assert (await get(ids[0], 1)).status_code == 404  # someone else's test
            assert (await get(ids[1], 0)).status_code == 409  # still being taken: would give away the answers

            async def locked(*_):
                return False
            monkeypatch.setattr(free_plan, "has_analytics", locked)
            assert (await get(ids[0], 0)).status_code == 403
    finally:
        if previous:
            app.dependency_overrides[get_async_session] = previous
        else:
            app.dependency_overrides.pop(get_async_session, None)
