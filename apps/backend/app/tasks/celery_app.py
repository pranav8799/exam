from celery import Celery
from kombu import Queue
from app.config.settings import get_settings
from app.config.logger import setup_logger

logger = setup_logger("CeleryApp")
settings = get_settings()

celery_app = Celery(
    "exam_platform_tasks",
    broker=settings.CELERY_BROKER_URL,
    backend=settings.CELERY_RESULT_BACKEND,
)

from celery.schedules import crontab

# Uploads take under two minutes while a paper's Hindi/Marathi translation can take an hour, so
# each kind of job has its own queue and its own worker: an upload never waits behind a translation.
# Start one worker per queue, e.g. `celery -A app.tasks.celery_app worker -Q extraction` and
# `... worker -Q translation,celery`. A worker started without -Q consumes all three queues.
EXTRACTION_QUEUE = "extraction"
TRANSLATION_QUEUE = "translation"
# Messages queued before the split sit in Celery's default queue; the translation worker drains it
DEFAULT_QUEUE = "celery"

# Time limits per job: the soft limit raises SoftTimeLimitExceeded inside the job so it can mark
# its pipeline run FAILED; the hard limit kills the process if the job doesn't stop by then. The
# gap is 10 minutes because asyncio.run() waits up to 5 minutes for a thread still running OCR or
# a translation batch before it returns.
EXTRACTION_SOFT_TIME_LIMIT_SECONDS = 20 * 60
EXTRACTION_TIME_LIMIT_SECONDS = 30 * 60
# A translation run (Admin -> Translations) covers many papers; past this it closes as "stopped" and the
# admin starts another, which continues with what is still missing. Below the broker visibility timeout.
TRANSLATION_SOFT_TIME_LIMIT_SECONDS = 100 * 60
TRANSLATION_TIME_LIMIT_SECONDS = 110 * 60
DEFAULT_TIME_LIMIT_SECONDS = 60 * 60

# Redis hands a message to a worker again when it isn't acknowledged within this window. Messages
# are acknowledged when their job ends (task_acks_late), so the window must outlast the longest
# job; with Redis's 1-hour default, jobs that waited or ran past an hour were delivered twice.
BROKER_VISIBILITY_TIMEOUT_SECONDS = 2 * 60 * 60

celery_app.conf.update(
    imports=[
        "app.tasks.exam_tasks",
        "app.tasks.sync_tasks",
        "app.tasks.translation_tasks",
    ],  # Explicitly import task modules for Celery autodiscovery
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="UTC",
    enable_utc=True,
    task_track_started=True,
    # Each queue needs its own routing key: a Queue declared without one gets the default key
    # ("celery"), and Redis then copies every message into all three queues
    task_queues=(
        Queue(EXTRACTION_QUEUE, routing_key=EXTRACTION_QUEUE),
        Queue(TRANSLATION_QUEUE, routing_key=TRANSLATION_QUEUE),
        Queue(DEFAULT_QUEUE, routing_key=DEFAULT_QUEUE),
    ),
    task_default_queue=DEFAULT_QUEUE,
    task_default_routing_key=DEFAULT_QUEUE,
    task_routes={
        "process_exam_pdf_task": {"queue": EXTRACTION_QUEUE},
        "sync_exam_s3_task": {"queue": EXTRACTION_QUEUE},
        "import_language_pdf_task": {"queue": EXTRACTION_QUEUE},
        "translation_run_task": {"queue": TRANSLATION_QUEUE},
    },
    task_time_limit=DEFAULT_TIME_LIMIT_SECONDS,
    # Take one job at a time and acknowledge it when it ends: a busy worker no longer holds
    # waiting jobs that Redis would hand out again after the visibility timeout
    worker_prefetch_multiplier=1,
    task_acks_late=True,
    # A job killed by its time limit or a crash is acknowledged, never re-run in a loop
    task_acks_on_failure_or_timeout=True,
    task_reject_on_worker_lost=False,
    broker_transport_options={"visibility_timeout": BROKER_VISIBILITY_TIMEOUT_SECONDS},
    result_backend_transport_options={"visibility_timeout": BROKER_VISIBILITY_TIMEOUT_SECONDS},
    task_always_eager=settings.CELERY_TASK_ALWAYS_EAGER,
    task_eager_propagates=True,
    beat_schedule={},
)

if settings.CELERY_TASK_ALWAYS_EAGER:
    logger.warning(
        "CELERY_TASK_ALWAYS_EAGER is Enabled. Celery tasks will execute synchronously in-memory without Redis broker."
    )


import time
from typing import Any, Dict

_worker_cache: Dict[str, Any] = {"status": False, "expires_at": 0.0}


def has_active_celery_workers(timeout: float = 0.2) -> bool:
    """Common utility checking if active Celery worker processes are online and listening on the queue.

    Optimized with short in-memory cache (5s) to prevent blocking broker inspection overhead
    on high-frequency status checks, and returns True immediately in eager execution mode.
    """
    if settings.CELERY_TASK_ALWAYS_EAGER:
        return True

    now = time.monotonic()
    if now < _worker_cache["expires_at"]:
        return bool(_worker_cache["status"])

    try:
        i = celery_app.control.inspect(timeout=timeout)
        workers = i.ping()
        is_active = bool(workers)
        _worker_cache["status"] = is_active
        _worker_cache["expires_at"] = now + 5.0
        return is_active
    except Exception:
        _worker_cache["status"] = False
        _worker_cache["expires_at"] = now + 2.0
        return False


from celery.signals import worker_process_init  # noqa: E402


@worker_process_init.connect
def _start_central_log(**_kwargs):
    """Each worker process saves its warnings, errors and key events in the central log (Admin -> Logs)."""
    try:
        from app.services.app_log_service import install
        install()
    except Exception as err:  # the worker must start even if the log cannot
        print(f"Central log not started in this worker: {err}")
