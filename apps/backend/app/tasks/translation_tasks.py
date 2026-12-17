"""
Celery background tasks for Question Translation Pipeline and Midnight Reconciliation.
"""

import uuid
import asyncio
from typing import Optional, List, Dict, Any
from celery.exceptions import SoftTimeLimitExceeded
from app.tasks.celery_app import (
    celery_app,
    TRANSLATION_SOFT_TIME_LIMIT_SECONDS,
    TRANSLATION_TIME_LIMIT_SECONDS,
)
from app.config.logger import setup_logger, TaskLoggerAdapter
from app.services.translation_service import QuestionTranslationService

logger = setup_logger("TranslationTasks")


async def mark_translation_timed_out(exam_id_str: str, limit_seconds: int) -> None:
    """Records a translation stopped by its time limit as FAILED instead of leaving it RUNNING.

    Everything already saved is kept: the next run (the nightly job or a manual retry) only
    translates what is still missing.
    """
    if not str(exam_id_str).isdigit():
        return
    from app.db.session import managed_async_session
    from app.services.pipeline_management_service import PipelineManagementService
    async with managed_async_session() as session:
        await PipelineManagementService(session).update_pipeline_status(
            exam_id=int(exam_id_str),
            pipeline_type="QUESTION_TRANSLATION",
            status="FAILED",
            current_step="TIMED_OUT",
            progress_percent=0.0,
            error_log=(
                f"Translation stopped after {limit_seconds // 60} minutes (time limit). "
                "Saved translations are kept; the nightly job continues with the rest."
            ),
        )


@celery_app.task(
    name="translate_exam_questions_task",
    soft_time_limit=TRANSLATION_SOFT_TIME_LIMIT_SECONDS,
    time_limit=TRANSLATION_TIME_LIMIT_SECONDS,
)
def translate_exam_questions_task(
    exam_id_str: str,
    target_languages: Optional[List[str]] = None,
    task_id: Optional[str] = None,
    execution_engine: str = "Celery Worker",
):
    """Celery background worker entry point to translate an exam's questions into the active translation languages."""
    t_id = task_id or str(uuid.uuid4())
    log = TaskLoggerAdapter(logger, task_id=t_id)
    log.info(f"⚡ [CELERY WORKER DISPATCH] Translating Exam '{exam_id_str}' (Task ID: {t_id})")
    try:
        return asyncio.run(
            async_translate_exam(
                exam_id_str=exam_id_str,
                target_languages=target_languages,
                task_id=t_id,
                execution_engine=execution_engine,
            )
        )
    except SoftTimeLimitExceeded:
        log.error(
            f"⏱️ [TRANSLATION TIMED OUT] Exam '{exam_id_str}' passed {TRANSLATION_SOFT_TIME_LIMIT_SECONDS}s; marking it FAILED."
        )
        try:
            asyncio.run(mark_translation_timed_out(exam_id_str, TRANSLATION_SOFT_TIME_LIMIT_SECONDS))
        except Exception as db_err:
            log.error(f"Could not record the timeout for exam '{exam_id_str}': {db_err}")
        raise


async def async_translate_exam(
    exam_id_str: str,
    target_languages: Optional[List[str]] = None,
    task_id: Optional[str] = None,
    execution_engine: str = "FastAPI BackgroundTasks",
) -> Dict[str, Any]:
    """Async runner for exam question translation."""
    t_id = task_id or str(uuid.uuid4())
    log = TaskLoggerAdapter(logger, task_id=t_id)

    from app.config.settings import get_settings
    if not get_settings().ENABLE_TRANSLATION_PIPELINE:
        log.info(f"🚫 [TRANSLATION DISABLED] Skipping translation for Exam '{exam_id_str}'")
        return {"status": "DISABLED", "message": "Translation pipeline is disabled."}

    exam_id = int(exam_id_str)

    log.info("=" * 70)
    log.info(f"🌐 [TRANSLATION TASK STARTED] Engine: {execution_engine} | Exam ID: {exam_id}")
    log.info("=" * 70)

    service = QuestionTranslationService()
    return await service.translate_exam(
        exam_id=exam_id, target_languages=target_languages, task_id=t_id
    )


@celery_app.task(
    name="reconcile_missing_translations_task",
    soft_time_limit=TRANSLATION_SOFT_TIME_LIMIT_SECONDS,
    time_limit=TRANSLATION_TIME_LIMIT_SECONDS,
)
def reconcile_missing_translations_task(
    task_id: Optional[str] = None,
    execution_engine: str = "Celery Beat / Midnight Job",
):
    """Midnight automated scheduled maintenance task to backfill any missing translations across all exams."""
    t_id = task_id or str(uuid.uuid4())
    log = TaskLoggerAdapter(logger, task_id=t_id)
    log.info(f"🌙 [CELERY BEAT DISPATCH] Running Midnight Missing Translations Reconciliation (Task ID: {t_id})")
    return asyncio.run(
        async_reconcile_missing_translations(
            task_id=t_id, execution_engine=execution_engine
        )
    )


async def async_reconcile_missing_translations(
    task_id: Optional[str] = None,
    execution_engine: str = "Scheduler",
) -> Dict[str, Any]:
    """Async runner for midnight reconciliation."""
    t_id = task_id or str(uuid.uuid4())
    log = TaskLoggerAdapter(logger, task_id=t_id)

    from app.config.settings import get_settings
    if not get_settings().ENABLE_TRANSLATION_PIPELINE:
        log.info("🚫 [MIDNIGHT RECONCILIATION DISABLED] Skipping reconciliation task.")
        return {"status": "DISABLED", "message": "Translation pipeline is disabled."}

    log.info(f"🌙 [MIDNIGHT RECONCILIATION STARTED] Engine: {execution_engine} (Task ID: {t_id})")

    service = QuestionTranslationService()
    return await service.reconcile_all_missing_translations()
