"""Live progress of a paper's question extraction, kept on its DOCUMENT_EXTRACTION pipeline run.

The admin upload screen polls /admin/exams/pipeline-status and shows the run's step and percent:

    QUEUED   WAITING_FOR_WORKER                      0%   (jobs ahead of it are counted by queue time)
    RUNNING  EXTRACTING_DOCUMENT_WITH_DOCLING_OCR   10%   reading the PDF (text layer or OCR)
    RUNNING  PARSING_QUESTIONS                      40%   splitting the text into questions
    RUNNING  SAVING_QUESTIONS                    40-95%   saved batch by batch
    RUNNING  FINALIZING_EXTRACTION                  97%
    COMPLETED                                      100%   (PipelineManagementService.on_pipeline_1_completed)

A progress write never fails the extraction itself: errors are logged and swallowed.
"""
from datetime import datetime, timezone

from sqlmodel.ext.asyncio.session import AsyncSession

from app.config.logger import setup_logger

logger = setup_logger("ExtractionProgress")

EXTRACTION_PIPELINE = "DOCUMENT_EXTRACTION"

STEP_QUEUED = "WAITING_FOR_WORKER"
STEP_READING = "EXTRACTING_DOCUMENT_WITH_DOCLING_OCR"
STEP_PARSING = "PARSING_QUESTIONS"
STEP_SAVING = "SAVING_QUESTIONS"
STEP_FINALIZING = "FINALIZING_EXTRACTION"

READING_PERCENT = 10.0
PARSING_PERCENT = 40.0
SAVING_END_PERCENT = 95.0
FINALIZING_PERCENT = 97.0


def saving_percent(handled: int, total: int) -> float:
    """Percent once `handled` of `total` questions are saved: 40% at none, 95% at all."""
    if total <= 0:
        return SAVING_END_PERCENT
    share = min(max(handled, 0), total) / total
    return round(PARSING_PERCENT + (SAVING_END_PERCENT - PARSING_PERCENT) * share, 1)


async def _restart_run(session: AsyncSession, exam_id: int, status: str, step: str, percent: float) -> None:
    """Sets the run's status and starts its clock again, so queue order and elapsed time are this attempt's."""
    from app.services.pipeline_management_service import PipelineManagementService

    pm = PipelineManagementService(session)
    run = await pm.get_or_create_pipeline_run(exam_id, EXTRACTION_PIPELINE)
    run.started_at = datetime.now(timezone.utc)
    run.completed_at = None
    run.error_log = None
    session.add(run)
    # Same session, so this commit also saves the clock reset above
    await pm.update_pipeline_status(exam_id, EXTRACTION_PIPELINE, status, step, percent)


async def mark_extraction_queued(session: AsyncSession, exam_id: int) -> None:
    """Records that the paper waits on the extraction queue for a free Celery worker."""
    try:
        await _restart_run(session, exam_id, "QUEUED", STEP_QUEUED, 0.0)
    except Exception as err:
        logger.warning(f"Could not mark extraction of exam {exam_id} as queued: {err}")


async def mark_extraction_started(exam_id: int) -> None:
    """Called by the worker when it picks the paper up: the run becomes RUNNING, reading the PDF."""
    from app.db.session import managed_async_session

    try:
        async with managed_async_session() as session:
            await _restart_run(session, exam_id, "RUNNING", STEP_READING, READING_PERCENT)
    except Exception as err:
        logger.warning(f"Could not mark extraction of exam {exam_id} as started: {err}")


async def report_extraction_progress(exam_id: int, step: str, percent: float) -> None:
    """Moves a running extraction to `step` at `percent`."""
    from app.db.session import managed_async_session
    from app.services.pipeline_management_service import PipelineManagementService

    try:
        async with managed_async_session() as session:
            await PipelineManagementService(session).update_pipeline_status(
                exam_id, EXTRACTION_PIPELINE, "RUNNING", step, percent
            )
    except Exception as err:
        logger.warning(f"Could not report extraction progress for exam {exam_id}: {err}")
