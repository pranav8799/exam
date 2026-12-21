"""Celery task for translation runs (Admin -> Translations), on the translation queue (worker-translation).

There is one translation task: translation_run_task(run_id), dispatched when an admin starts a run. Nothing
else translates: not an upload, not a schedule, not a student opening a paper.
"""
import asyncio
from celery.exceptions import SoftTimeLimitExceeded

from app.config.logger import setup_logger, TaskLoggerAdapter
from app.tasks.celery_app import (
    celery_app,
    TRANSLATION_SOFT_TIME_LIMIT_SECONDS,
    TRANSLATION_TIME_LIMIT_SECONDS,
)

logger = setup_logger("TranslationTasks")


async def mark_run_timed_out(run_id: int, limit_seconds: int) -> None:
    """Closes a run stopped by the worker's time limit as 'stopped' instead of leaving it running.

    Everything already saved is kept: the next run only translates what is still missing.
    """
    from datetime import datetime, timezone
    from app.db.session import managed_async_session
    from app.db.models.ops import TranslationRun

    async with managed_async_session() as session:
        run = await session.get(TranslationRun, run_id)
        if run is None or run.status not in ("queued", "running"):
            return
        run.status, run.error_code = "stopped", "time_limit"
        run.error_message = (f"The run reached the worker's {limit_seconds // 60}-minute limit. Everything translated "
                             "so far is saved; start a new run to continue with the rest.")
        run.finished_at = run.heartbeat_at = datetime.now(timezone.utc)
        session.add(run)
        await session.commit()


async def async_translation_run(run_id: int):
    from app.services.translation_backfill_service import TranslationRunner
    return await TranslationRunner().execute(run_id)


@celery_app.task(
    name="translation_run_task",
    soft_time_limit=TRANSLATION_SOFT_TIME_LIMIT_SECONDS,
    time_limit=TRANSLATION_TIME_LIMIT_SECONDS,
)
def translation_run_task(run_id: int):
    """Executes translation run #run_id (created by the admin API) on the translation worker."""
    log = TaskLoggerAdapter(logger, task_id=f"translation-run-{run_id}")
    log.info(f"🌐 Translation run #{run_id} picked up by the translation worker.")
    try:
        run = asyncio.run(async_translation_run(int(run_id)))
        return {"run_id": run_id, "status": getattr(run, "status", None)}
    except SoftTimeLimitExceeded:
        log.error(f"⏱️ Translation run #{run_id} passed {TRANSLATION_SOFT_TIME_LIMIT_SECONDS}s; closing it as stopped.")
        try:
            asyncio.run(mark_run_timed_out(int(run_id), TRANSLATION_SOFT_TIME_LIMIT_SECONDS))
        except Exception as db_err:
            log.error(f"Could not record the time limit for translation run #{run_id}: {db_err}")
        raise
