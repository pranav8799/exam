"""Live extraction progress: queued → reading → parsing → saving k/n → done, with place in line."""
import asyncio
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool
from sqlmodel import SQLModel, select
from sqlmodel.ext.asyncio.session import AsyncSession

from app.cache.redis_cache import RedisCache
from app.db.models import Exam
from app.db.models.enums import DifficultyLevel, ExamStatus
from app.db.models.pipeline_run import PipelineRun
from app.pipeline import progress
from app.pipeline.batch_processor import BatchQuestionRegistrar
from app.pipeline.regex_question_parser import QuestionRecord


@pytest.fixture
async def session_factory():
    engine = create_async_engine(
        "sqlite+aiosqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    async with engine.begin() as conn:
        await conn.run_sync(SQLModel.metadata.create_all)
    yield async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)
    await engine.dispose()


@pytest.fixture(autouse=True)
def no_cache_invalidation():
    with patch("app.cache.invalidate_pipeline_status_cache", new=AsyncMock()):
        yield


def record(number: int) -> QuestionRecord:
    return QuestionRecord(
        question_number=number,
        subject_raw="History",
        topic_raw="Ancient India",
        subtopic_raw="Literature",
        difficulty_raw="Easy",
        difficulty=DifficultyLevel.EASY,
        stem=f"Question {number}?",
        statement_lines=[],
        options={"A": "a", "B": "b", "C": "c", "D": "d"},
        answer_label="A",
        answer_text="a",
        solution_text="Because.",
        common_mistake="",
        reverse_logic={},
        page_numbers=[1],
        pictures=[],
        tables=[],
        extraction_confidence=1.0,
        extraction_issues=[],
    )


def test_saving_percent_runs_from_parsing_to_almost_done():
    assert progress.saving_percent(0, 120) == progress.PARSING_PERCENT
    assert progress.saving_percent(60, 120) == 67.5
    assert progress.saving_percent(120, 120) == progress.SAVING_END_PERCENT
    assert progress.saving_percent(200, 120) == progress.SAVING_END_PERCENT
    assert progress.saving_percent(0, 0) == progress.SAVING_END_PERCENT


@pytest.mark.anyio
async def test_saver_reports_after_every_batch(session_factory):
    async with session_factory() as s:
        exam = Exam(code="PROGRESS-1", name="Progress", status=ExamStatus.PENDING_HUMAN_REVIEW, total_questions=25)
        s.add(exam)
        await s.commit()
        exam_id = exam.id

    @asynccontextmanager
    async def test_session():
        async with session_factory() as s:
            yield s

    reports = []

    async def on_batch_done(handled, total):
        reports.append((handled, total))

    summary = await BatchQuestionRegistrar(batch_size=10, session_factory=test_session).commit_question_records_in_batches(
        exam_id=exam_id, records=[record(n) for n in range(1, 26)], storage=MagicMock(), on_batch_done=on_batch_done
    )

    assert summary.total_processed_questions == 25
    assert reports == [(10, 25), (20, 25), (25, 25)]


@pytest.mark.anyio
async def test_a_failing_progress_report_does_not_stop_saving(session_factory):
    async with session_factory() as s:
        exam = Exam(code="PROGRESS-2", name="Progress", status=ExamStatus.PENDING_HUMAN_REVIEW, total_questions=12)
        s.add(exam)
        await s.commit()
        exam_id = exam.id

    @asynccontextmanager
    async def test_session():
        async with session_factory() as s:
            yield s

    summary = await BatchQuestionRegistrar(batch_size=10, session_factory=test_session).commit_question_records_in_batches(
        exam_id=exam_id,
        records=[record(n) for n in range(1, 13)],
        storage=MagicMock(),
        on_batch_done=AsyncMock(side_effect=RuntimeError("db down")),
    )

    assert summary.total_processed_questions == 12
    assert summary.failed_batches == 0


@pytest.mark.anyio
async def test_queueing_starts_a_fresh_attempt(session_factory):
    async with session_factory() as s:
        exam = Exam(code="PROGRESS-3", name="Progress", status=ExamStatus.PENDING_HUMAN_REVIEW)
        s.add(exam)
        await s.commit()
        long_ago = datetime.now(timezone.utc) - timedelta(days=3)
        s.add(PipelineRun(
            exam_id=exam.id, pipeline_type="DOCUMENT_EXTRACTION", status="FAILED",
            current_step="TIMED_OUT", progress_percent=0.0, error_log="old failure",
            started_at=long_ago, completed_at=long_ago,
        ))
        await s.commit()
        exam_id = exam.id

    async with session_factory() as s:
        await progress.mark_extraction_queued(s, exam_id)

    async with session_factory() as s:
        run = (await s.exec(select(PipelineRun).where(PipelineRun.exam_id == exam_id))).one()
    assert (run.status, run.current_step, run.progress_percent) == ("QUEUED", progress.STEP_QUEUED, 0.0)
    assert run.error_log is None and run.completed_at is None
    started = run.started_at if run.started_at.tzinfo else run.started_at.replace(tzinfo=timezone.utc)
    assert datetime.now(timezone.utc) - started < timedelta(minutes=1)


@pytest.mark.anyio
async def test_status_shows_place_in_line_and_live_percent(session_factory):
    from app.routers.admin import _compute_exam_pipeline_statuses

    now = datetime.now(timezone.utc)
    async with session_factory() as s:
        exams = {
            name: Exam(code=name, name=name, source_year=2024, status=ExamStatus.PENDING_HUMAN_REVIEW,
                       total_questions=120, pdf_path=f"papers/{name}.pdf")
            for name in ("running", "first", "second")
        }
        s.add_all(exams.values())
        await s.commit()
        s.add_all([
            PipelineRun(exam_id=exams["running"].id, pipeline_type="DOCUMENT_EXTRACTION", status="RUNNING",
                        current_step=progress.STEP_SAVING, progress_percent=67.5, started_at=now - timedelta(minutes=1)),
            PipelineRun(exam_id=exams["second"].id, pipeline_type="DOCUMENT_EXTRACTION", status="QUEUED",
                        current_step=progress.STEP_QUEUED, started_at=now - timedelta(seconds=10)),
            PipelineRun(exam_id=exams["first"].id, pipeline_type="DOCUMENT_EXTRACTION", status="QUEUED",
                        current_step=progress.STEP_QUEUED, started_at=now - timedelta(seconds=30)),
        ])
        await s.commit()
        ids = {name: str(e.id) for name, e in exams.items()}

        # The API that dispatched the queued jobs sees them as PENDING Celery tasks, i.e. "running"
        with patch("app.services.task_registry.task_registry.is_running", return_value=True):
            rows = {r["id"]: r for r in await _compute_exam_pipeline_statuses(s)}

    running, first, second = rows[ids["running"]], rows[ids["first"]], rows[ids["second"]]
    assert running["stage1_status"] == "IN_PROGRESS"
    assert running["stage1_progress"] == 67.5
    assert running["stage1_queue_position"] is None
    assert (first["stage1_status"], first["stage1_queue_position"]) == ("QUEUED", 1)
    assert (second["stage1_status"], second["stage1_queue_position"]) == ("QUEUED", 2)
    assert first["stage1_started_at"]


def test_redis_cache_gets_a_new_client_for_each_event_loop():
    """A Celery job runs in its own asyncio.run() loop; reusing the last job's client failed."""
    cache = RedisCache(redis_url="redis://127.0.0.1:9999/1")

    async def client_now():
        first = cache._client
        assert cache._client is first  # stable within one loop
        return first

    first_job = asyncio.run(client_now())
    second_job = asyncio.run(client_now())
    assert first_job is not second_job
