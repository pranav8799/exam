"""Celery queue routing, duplicate-delivery settings and time-limit handling for pipeline jobs."""
import importlib

import pytest
from celery.exceptions import SoftTimeLimitExceeded

from app.tasks import exam_tasks, translation_tasks
from app.tasks.celery_app import celery_app

# app.tasks re-exports the Celery instance as `celery_app`, which hides the module of that name
celery_module = importlib.import_module("app.tasks.celery_app")


def _queue_of(task_name: str) -> str:
    return celery_app.amqp.router.route({}, task_name)["queue"].name


def test_extraction_and_translation_use_separate_queues():
    assert _queue_of("process_exam_pdf_task") == celery_module.EXTRACTION_QUEUE
    assert _queue_of("sync_exam_s3_task") == celery_module.EXTRACTION_QUEUE
    assert _queue_of("translation_run_task") == celery_module.TRANSLATION_QUEUE
    # Nothing else translates: no per-paper or nightly translation task exists any more
    assert "translate_exam_questions_task" not in celery_app.tasks
    assert "reconcile_missing_translations_task" not in celery_app.tasks
    # A worker started without -Q still consumes every queue, including messages from before the split
    names = {q.name for q in celery_app.conf.task_queues}
    assert names == {"extraction", "translation", "celery"}


def test_waiting_jobs_are_not_delivered_twice():
    conf = celery_app.conf
    assert conf.worker_prefetch_multiplier == 1
    assert conf.task_acks_late is True
    assert conf.task_acks_on_failure_or_timeout is True
    assert conf.task_reject_on_worker_lost is False
    # The message stays unacknowledged while its job runs, so Redis must not re-deliver it before
    # the longest job's hard limit
    longest = max(celery_module.EXTRACTION_TIME_LIMIT_SECONDS, celery_module.TRANSLATION_TIME_LIMIT_SECONDS)
    assert conf.broker_transport_options["visibility_timeout"] > longest


def test_each_job_type_has_its_own_time_limits():
    pdf = celery_app.tasks["process_exam_pdf_task"]
    trans = celery_app.tasks["translation_run_task"]
    assert pdf.soft_time_limit < pdf.time_limit <= 30 * 60
    assert trans.soft_time_limit < trans.time_limit
    # Leave room for asyncio.run() to wait for a running OCR/translation thread before the hard kill
    assert pdf.time_limit - pdf.soft_time_limit >= 5 * 60
    assert trans.time_limit - trans.soft_time_limit >= 5 * 60


def test_extraction_timeout_marks_the_run_failed(monkeypatch):
    marked = []

    async def times_out(*args, **kwargs):
        raise SoftTimeLimitExceeded()

    async def record(exam_id_str, limit_seconds):
        marked.append((exam_id_str, limit_seconds))

    monkeypatch.setattr(exam_tasks, "async_process_exam_pdf", times_out)
    monkeypatch.setattr(exam_tasks, "mark_extraction_timed_out", record)

    with pytest.raises(SoftTimeLimitExceeded):
        exam_tasks.process_exam_pdf_task.run("42", "uploads/paper.pdf", "Paper", "t-1")
    assert marked == [("42", celery_module.EXTRACTION_SOFT_TIME_LIMIT_SECONDS)]


def test_translation_run_timeout_closes_the_run(monkeypatch):
    marked = []

    async def times_out(*args, **kwargs):
        raise SoftTimeLimitExceeded()

    async def record(run_id, limit_seconds):
        marked.append((run_id, limit_seconds))

    monkeypatch.setattr(translation_tasks, "async_translation_run", times_out)
    monkeypatch.setattr(translation_tasks, "mark_run_timed_out", record)

    with pytest.raises(SoftTimeLimitExceeded):
        translation_tasks.translation_run_task.run(7)
    assert marked == [(7, celery_module.TRANSLATION_SOFT_TIME_LIMIT_SECONDS)]


def test_extraction_success_is_not_marked_failed(monkeypatch):
    marked = []

    async def succeeds(*args, **kwargs):
        return {"status": "SUCCESS"}

    async def record(*args):
        marked.append(args)

    monkeypatch.setattr(exam_tasks, "async_process_exam_pdf", succeeds)
    monkeypatch.setattr(exam_tasks, "mark_extraction_timed_out", record)

    assert exam_tasks.process_exam_pdf_task.run("42", "uploads/paper.pdf")["status"] == "SUCCESS"
    assert marked == []


def test_each_queue_has_its_own_routing_key():
    # A Queue declared without a routing key gets the default ("celery"); on Redis every message
    # then lands in all queues sharing that key and runs once per queue
    keys = {q.name: q.routing_key for q in celery_app.conf.task_queues}
    assert keys == {"extraction": "extraction", "translation": "translation", "celery": "celery"}


def test_a_published_job_lands_in_exactly_one_queue():
    """Publishes the way Celery does (the routed queue's exchange and routing key) through kombu's
    in-memory transport, which routes like the Redis transport, and counts the copies per queue."""
    from kombu import Connection, Producer

    queues = list(celery_app.conf.task_queues)
    with Connection("memory://") as conn:
        channel = conn.channel()
        for queue in queues:
            queue(channel).declare()
            channel.queue_purge(queue.name)
        producer = Producer(channel)
        for task_name in ("process_exam_pdf_task", "translation_run_task"):
            routed = celery_app.amqp.router.route({}, task_name)["queue"]
            producer.publish({"task": task_name}, exchange=routed.exchange, routing_key=routed.routing_key)
        sizes = {q.name: channel._size(q.name) for q in queues}
    assert sizes == {"extraction": 1, "translation": 1, "celery": 0}
