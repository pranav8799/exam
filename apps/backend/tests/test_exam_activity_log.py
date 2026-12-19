"""Paper activity log: every step a paper goes through is recorded with its time, and the journey summary."""
from types import SimpleNamespace

import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool
from sqlmodel import SQLModel, select
from sqlmodel.ext.asyncio.session import AsyncSession

from app.db.models import Exam, ExamActivityLog, ExamStatus, Question, QuestionStatus, User
from app.db.models.search_index import QuestionSimilarityList
from app.services import exam_activity_service as activity
from app.services.vector.search_index import algo_version


@pytest.fixture
async def factory():
    engine = create_async_engine(
        "sqlite+aiosqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    async with engine.begin() as conn:
        await conn.run_sync(SQLModel.metadata.create_all)
    yield async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    await engine.dispose()


async def _paper(session, n_questions=3, status=QuestionStatus.PENDING_HUMAN_REVIEW):
    exam = Exam(code="UPSC_PRE_2024", name="UPSC Prelims 2024", source_year=2024,
                status=ExamStatus.PENDING_HUMAN_REVIEW, pdf_path="uploads/question_papers/x/SET_A/upsc.pdf")
    session.add(exam)
    await session.commit()
    await session.refresh(exam)
    qs = [Question(exam_id=exam.id, question_number_in_paper=i + 1, status=status) for i in range(n_questions)]
    session.add_all(qs)
    await session.commit()
    for q in qs:
        await session.refresh(q)
    return exam, qs


async def _log(session, **filters):
    return (await activity.list_activity(session, **filters))["items"]


@pytest.mark.anyio
async def test_record_keeps_time_person_and_paper_name(factory):
    async with factory() as session:
        exam, _ = await _paper(session)
        admin = User(email="owner@example.com", full_name="Site Owner", hashed_password="x")
        session.add(admin)
        await session.commit()
        await session.refresh(admin)

        await activity.record("PDF_UPLOADED", stage="upload", status=activity.SUCCESS, exam=exam, actor=admin,
                              message="PDF 'upsc.pdf' uploaded.", details={"filename": "upsc.pdf"}, session=session)
        await activity.record("EXTRACTION_STARTED", stage="extraction", status=activity.STARTED, exam_id=exam.id,
                              message="Extraction started", session_factory=factory)

        items = await _log(session, exam_id=exam.id)
        assert [i["action"] for i in items] == ["EXTRACTION_STARTED", "PDF_UPLOADED"]  # newest first
        upload = items[1]
        assert upload["actor_email"] == "owner@example.com" and upload["actor_name"] == "Site Owner"
        assert upload["source"] == "admin" and items[0]["source"] == "system"
        assert upload["exam_label"] == "UPSC Prelims 2024 [UPSC_PRE_2024]"
        assert upload["details"] == {"filename": "upsc.pdf"}
        assert upload["created_at"].endswith("+00:00")  # exact time, in UTC, for the browser to localise


@pytest.mark.anyio
async def test_question_review_events(factory):
    async with factory() as session:
        exam, (q1, q2, q3) = await _paper(session)
        before = q1.status
        q1.status = QuestionStatus.PUBLISHED
        q2.status = QuestionStatus.REJECTED
        session.add_all([q1, q2])
        await session.commit()

        await activity.record_question_change(session, q1.id, before, actor=None)
        await activity.record_question_change(session, q2.id, QuestionStatus.PENDING_HUMAN_REVIEW, reason="Wrong key")
        await activity.record_question_change(session, q1.id, QuestionStatus.PUBLISHED)  # saved again
        await activity.record_question_change(session, q3.id, q3.status, deleted_number=3, deleted_exam_id=exam.id)

        by_action = {i["action"]: i for i in await _log(session, exam_id=exam.id)}
        assert by_action["QUESTION_APPROVED"]["message"] == "Q1 approved and published"
        assert by_action["QUESTION_REJECTED"]["message"] == "Q2 rejected: Wrong key"
        assert by_action["QUESTION_EDITED"]["status"] == "info"
        assert by_action["QUESTION_DELETED"]["details"]["question_number"] == 3

        # The paper-level view can leave the per-question events out
        assert await _log(session, exam_id=exam.id, hide_question_events=True) == [
            i for i in await _log(session, exam_id=exam.id) if i["action"] == "QUESTION_DELETED"
        ]


@pytest.mark.anyio
async def test_log_survives_paper_deletion_and_never_raises(factory):
    async with factory() as session:
        exam, _ = await _paper(session, n_questions=0)
        exam_id, label = exam.id, activity.exam_label(exam)
        await session.delete(exam)
        await session.commit()
        await activity.record("EXAM_DELETED", stage="delete", status=activity.WARNING, exam_id=exam_id,
                              label=label, message="Paper deleted", session=session)
        items = await _log(session, search="upsc prelims")
        assert items[0]["exam_id"] == exam_id and items[0]["exam_label"] == label

    # A broken database must not break the action being logged
    broken = lambda: (_ for _ in ()).throw(RuntimeError("db down"))  # noqa: E731
    await activity.record("X", stage="upload", session_factory=broken)


@pytest.mark.anyio
async def test_search_index_run_logs_one_entry_per_paper(factory):
    async with factory() as session:
        exam_a, qa = await _paper(session, n_questions=2)
        exam_b = Exam(code="MPSC_2023", name="MPSC 2023", source_year=2023)
        session.add(exam_b)
        await session.commit()
        await session.refresh(exam_b)
        qb = Question(exam_id=exam_b.id, question_number_in_paper=1)
        session.add(qb)
        await session.commit()
        await session.refresh(qb)

    run = SimpleNamespace(id=7, status="succeeded", trigger="admin", triggered_by_id=None,
                          options={"kind": "vectors"}, error_message=None)
    await activity.record_search_index_run(factory, run, [qa[0].id, qa[1].id, qb.id], [qa[0].id])

    async with factory() as session:
        rows = (await session.exec(select(ExamActivityLog).order_by(ExamActivityLog.id))).all()
    assert [(r.exam_id, r.action, r.details["questions"]) for r in rows] == [
        (exam_a.id, "VECTORS_BUILT", 2), (exam_b.id, "VECTORS_BUILT", 1), (exam_a.id, "SIMILAR_LISTS_BUILT", 1),
    ]
    assert all(r.source == "admin" and r.status == "success" for r in rows)


@pytest.mark.anyio
async def test_journey_shows_what_is_left(factory):
    async with factory() as session:
        exam, (q1, q2, _q3) = await _paper(session)
        journey = await activity.exam_journey(session, exam.id)
        steps = {s["key"]: s for s in journey["steps"]}
        assert steps["upload"]["state"] == "done" and steps["upload"]["detail"] == "upsc.pdf"
        assert steps["extraction"]["state"] == "done"
        assert steps["review"]["state"] == "pending" and "3 waiting for review" in steps["review"]["detail"]
        assert steps["publish"]["state"] == "pending"
        assert steps["similar"]["state"] == "pending"
        assert journey["ready"] is False

        # Everything approved and published, every published question has a list
        for q in (q1, q2, _q3):
            q.status = QuestionStatus.PUBLISHED
            session.add(q)
            session.add(QuestionSimilarityList(question_id=q.id, mode="all", subject_key="polity",
                                               subject_signature="s", algo_version=algo_version(False)))
        exam.status = ExamStatus.PUBLISHED
        exam.is_active = True
        session.add(exam)
        await session.commit()
        steps = {s["key"]: s for s in (await activity.exam_journey(session, exam.id))["steps"]}
        assert steps["review"]["state"] == "done"
        assert steps["publish"]["state"] == "done" and steps["publish"]["detail"] == "Visible to students"
        assert steps["similar"]["state"] == "done"


@pytest.mark.anyio
async def test_endpoints_return_the_log_and_the_journey(factory):
    from httpx import ASGITransport, AsyncClient
    from app.db.session import get_async_session
    from app.fastapi_server import app
    from app.routers.exam_activity import can_view

    async with factory() as session:
        exam, _ = await _paper(session, n_questions=2)
        await activity.record("PDF_UPLOADED", stage="upload", status=activity.SUCCESS, exam=exam,
                              message="PDF 'upsc.pdf' uploaded.", session=session)
        await activity.record("EXTRACTION_FAILED", stage="extraction", status=activity.FAILED, exam=exam,
                              message="Extraction failed: boom", session=session)

    async def override_session():
        async with factory() as s:
            yield s

    app.dependency_overrides[get_async_session] = override_session
    app.dependency_overrides[can_view] = lambda: SimpleNamespace(id=1)
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
            res = await ac.get("/api/v1/admin/exam-activity", params={"status": "failed"})
            assert res.status_code == 200
            assert [i["action"] for i in res.json()["items"]] == ["EXTRACTION_FAILED"]

            res = await ac.get(f"/api/v1/admin/exam-activity/exams/{exam.id}")
            assert res.status_code == 200
            body = res.json()
            assert body["total"] == 2 and body["journey"]["exam"]["id"] == exam.id
            assert [s["key"] for s in body["journey"]["steps"]] == [
                "upload", "extraction", "review", "publish", "translation", "vectors", "similar"]

            assert (await ac.get("/api/v1/admin/exam-activity/exams/999999")).status_code == 404
    finally:
        app.dependency_overrides.clear()
