"""Activity log for uploaded papers: who did what to which paper, and when.

Every step a paper goes through on its way to students writes one row in `exam_activity_logs`:

    upload → extraction → translation → review (per question) → publish → vectors → similar lists

plus stops, restarts, deletions and refused publishes. The admin reads it in Upload & Exam Pipeline
(the paper's drawer, and the "Activity log" button for every paper).

Writing a log entry must never break the action it records, so `record()` swallows every error, and it
always writes in a session of its own (on the caller's engine when a session is passed), after the
action's own commit: a failed log write can't roll back or expire the caller's objects.
"""
from __future__ import annotations

from collections import Counter
from datetime import datetime, timezone
from typing import Any, Dict, Iterable, List, Optional

from sqlmodel import col, func, or_, select
from sqlmodel.ext.asyncio.session import AsyncSession

from app.config.logger import setup_logger
from app.db.models.exam_activity import ExamActivityLog

logger = setup_logger("ExamActivity")

# Stages, in the order a paper goes through them
STAGES = ("upload", "extraction", "translation", "review", "publish", "vectors", "similar", "delete")

# Statuses
STARTED, SUCCESS, WARNING, FAILED, INFO = "started", "success", "warning", "failed", "info"


def exam_label(exam: Any) -> Optional[str]:
    """'UPSC Prelims (2024) - Set A [UPSC_PRE_2024_GS1]': the name people know, plus the code."""
    if exam is None:
        return None
    name = (getattr(exam, "name", None) or "").strip()
    code = (getattr(exam, "code", None) or "").strip()
    if name and code and code not in name:
        return f"{name} [{code}]"[:300]
    return (name or code)[:300] or None


def _actor_fields(actor: Any) -> Dict[str, Any]:
    if actor is None:
        return {}
    return {
        "actor_id": getattr(actor, "id", None),
        "actor_email": getattr(actor, "email", None),
        "actor_name": getattr(actor, "full_name", None),
    }


def _jsonable(value: Any) -> Any:
    """Details are stored as JSON: turn dates, enums and sets into plain values."""
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, dict):
        return {str(k): _jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [_jsonable(v) for v in value]
    if hasattr(value, "value"):
        return _jsonable(value.value)
    return str(value)


def _default_factory():
    from app.db.session import async_session_factory
    return async_session_factory


def _session_for(session: Optional[AsyncSession], session_factory):
    """A fresh session: on the caller's engine when given (same database, also in tests), else the app's."""
    if session is not None:
        return AsyncSession(bind=session.bind, expire_on_commit=False)
    return (session_factory or _default_factory())()


async def record(
    action: str,
    *,
    stage: str,
    status: str = INFO,
    message: str = "",
    exam_id: Optional[int] = None,
    exam: Any = None,
    label: Optional[str] = None,
    details: Optional[Dict[str, Any]] = None,
    actor: Any = None,
    actor_id: Optional[int] = None,
    source: Optional[str] = None,
    session: Optional[AsyncSession] = None,
    session_factory=None,
) -> None:
    """Append one entry. Never raises. Call it after the action's own commit."""
    await record_many(
        [dict(action=action, stage=stage, status=status, message=message, exam_id=exam_id, exam=exam,
              label=label, details=details, actor=actor, actor_id=actor_id, source=source)],
        session=session, session_factory=session_factory,
    )


async def record_many(
    entries: Iterable[Dict[str, Any]],
    *,
    session: Optional[AsyncSession] = None,
    session_factory=None,
) -> None:
    """Append several entries in one transaction (keys as for `record`). Never raises."""
    entries = list(entries)
    if not entries:
        return
    try:
        from app.db.models.hierarchy import Exam
        from app.db.models.user import User

        async with _session_for(session, session_factory) as s:
            labels: Dict[int, Optional[str]] = {}
            users: Dict[int, Any] = {}
            for e in entries:
                exam = e.get("exam")
                exam_id = e.get("exam_id") or (getattr(exam, "id", None) if exam is not None else None)
                label = e.get("label") or exam_label(exam)
                if label is None and exam_id:
                    if exam_id not in labels:
                        labels[exam_id] = exam_label(await s.get(Exam, exam_id))
                    label = labels[exam_id]
                actor = e.get("actor")
                if actor is None and e.get("actor_id"):
                    uid = e["actor_id"]
                    if uid not in users:
                        users[uid] = await s.get(User, uid)
                    actor = users[uid]
                fields = _actor_fields(actor)
                if not fields and e.get("actor_id"):
                    fields = {"actor_id": e["actor_id"]}
                s.add(ExamActivityLog(
                    exam_id=exam_id,
                    exam_label=label,
                    stage=e["stage"],
                    action=e["action"],
                    status=e.get("status") or INFO,
                    message=(e.get("message") or "")[:2000],
                    details=_jsonable(e.get("details")) or None,
                    source=e.get("source") or ("admin" if fields else "system"),
                    **fields,
                ))
            await s.commit()
    except Exception as err:  # the action itself already happened: only report
        logger.warning(f"Could not write {len(entries)} paper activity log entr(y/ies) "
                       f"({entries[0].get('action')}…): {err}")


# ── Question review ─────────────────────────────────────────────────────────

async def record_question_change(
    session: AsyncSession,
    question_id: int,
    before_status: Any,
    *,
    actor: Any = None,
    reason: Optional[str] = None,
    deleted_number: Optional[int] = None,
    deleted_exam_id: Optional[int] = None,
    created: bool = False,
) -> None:
    """Log a reviewer's change to one question: added, approved, rejected, edited or deleted. Never raises."""
    try:
        from app.db.models.question import Question

        def name(status: Any) -> Optional[str]:
            return getattr(status, "value", status) if status is not None else None

        before = name(before_status)
        if deleted_exam_id is not None:
            await record(
                "QUESTION_DELETED", stage="review", status=WARNING, exam_id=deleted_exam_id, actor=actor,
                message=f"Question {deleted_number if deleted_number is not None else f'#{question_id}'} deleted",
                details={"question_id": question_id, "question_number": deleted_number, "status_before": before},
                session=session,
            )
            return
        async with _session_for(session, None) as s:
            row = (await s.exec(
                select(Question.exam_id, Question.question_number_in_paper, Question.status)
                .where(Question.id == question_id)
            )).first()
        if row is None:
            return
        exam_id, number, after_raw = row
        after = name(after_raw)
        q = f"Q{number}" if number is not None else f"Question #{question_id}"
        if created:
            action, status, message = "QUESTION_ADDED", SUCCESS, f"{q} added by hand ({(after or '').replace('_', ' ').lower()})"
        elif after == "PUBLISHED" and before != "PUBLISHED":
            action, status, message = "QUESTION_APPROVED", SUCCESS, f"{q} approved and published"
        elif after == "REJECTED" and before != "REJECTED":
            action, status, message = "QUESTION_REJECTED", WARNING, f"{q} rejected" + (f": {reason}" if reason else "")
        elif after == before:
            action, status, message = "QUESTION_EDITED", INFO, f"{q} edited (still {(after or '').replace('_', ' ').lower()})"
        else:
            action, status, message = "QUESTION_STATUS_CHANGED", INFO, f"{q}: {before} → {after}"
        await record(
            action, stage="review", status=status, exam_id=exam_id, actor=actor, message=message,
            details={"question_id": question_id, "question_number": number, "status_before": before,
                     "status_after": after, **({"reason": reason} if reason else {})},
            session=session,
        )
    except Exception as err:
        logger.warning(f"Could not log the change to question #{question_id}: {err}")


# ── Search-index runs (vectors, similar lists) → one entry per paper ─────────

async def record_search_index_run(session_factory, run: Any, embedded_ids: Iterable[int],
                                  listed_ids: Iterable[int]) -> None:
    """After a vectors / similar-lists run: one entry per paper whose questions it touched. Never raises."""
    try:
        from app.db.models.question import Question

        embedded_ids, listed_ids = set(embedded_ids), set(listed_ids)
        if not embedded_ids and not listed_ids:
            return

        async def per_exam(ids: set) -> Dict[int, int]:
            counts: Counter = Counter()
            ordered = sorted(ids)
            async with session_factory() as s:
                for start in range(0, len(ordered), 900):
                    rows = (await s.exec(
                        select(Question.exam_id, func.count(Question.id))
                        .where(col(Question.id).in_(ordered[start:start + 900]))
                        .group_by(Question.exam_id)
                    )).all()
                    for exam_id, n in rows:
                        if exam_id is not None:
                            counts[exam_id] += int(n)
            return dict(counts)

        run_status = getattr(run, "status", None)
        status = {"succeeded": SUCCESS, "warning": WARNING, "failed": FAILED}.get(run_status, INFO)
        trigger = getattr(run, "trigger", None)
        source = {"admin": "admin", "cli": "script"}.get(trigger, "system")
        options = getattr(run, "options", None) or {}
        ranking = "Jina reranker" if options.get("use_reranker") else "fused ranking, no reranker"
        error = getattr(run, "error_message", None)
        tail = f" Run stopped: {error}" if run_status == "failed" and error else ""
        common = {"run_id": getattr(run, "id", None), "run_status": run_status, "trigger": trigger}

        entries: List[Dict[str, Any]] = []
        for exam_id, n in sorted((await per_exam(embedded_ids)).items()):
            entries.append(dict(
                action="VECTORS_BUILT", stage="vectors", status=status, exam_id=exam_id,
                actor_id=getattr(run, "triggered_by_id", None), source=source,
                message=f"Vectors (embeddings) built for {n} question(s) in search-index run #{common['run_id']}.{tail}",
                details={**common, "questions": n},
            ))
        for exam_id, n in sorted((await per_exam(listed_ids)).items()):
            entries.append(dict(
                action="SIMILAR_LISTS_BUILT", stage="similar", status=status, exam_id=exam_id,
                actor_id=getattr(run, "triggered_by_id", None), source=source,
                message=(f"Similar-question lists computed for {n} published question(s) "
                         f"({ranking}) in search-index run #{common['run_id']}.{tail}"),
                details={**common, "questions": n, "ranking": "rerank" if options.get("use_reranker") else "rrf"},
            ))
        await record_many(entries, session_factory=session_factory)
    except Exception as err:
        logger.warning(f"Could not log search-index run #{getattr(run, 'id', '?')} per paper: {err}")


# ── Reading ─────────────────────────────────────────────────────────────────

def entry_to_dict(row: ExamActivityLog) -> Dict[str, Any]:
    created = row.created_at
    if created is not None and created.tzinfo is None:  # SQLite returns naive datetimes
        created = created.replace(tzinfo=timezone.utc)
    return {
        "id": row.id,
        "exam_id": row.exam_id,
        "exam_label": row.exam_label,
        "stage": row.stage,
        "action": row.action,
        "status": row.status,
        "message": row.message,
        "details": row.details or {},
        "actor_id": row.actor_id,
        "actor_email": row.actor_email,
        "actor_name": row.actor_name,
        "source": row.source,
        "created_at": created.isoformat() if created else None,
    }


async def list_activity(
    session: AsyncSession,
    *,
    exam_id: Optional[int] = None,
    stage: Optional[str] = None,
    status: Optional[str] = None,
    search: Optional[str] = None,
    hide_question_events: bool = False,
    limit: int = 100,
    offset: int = 0,
) -> Dict[str, Any]:
    """Newest first, with the total for paging."""
    conditions = []
    if exam_id is not None:
        conditions.append(ExamActivityLog.exam_id == exam_id)
    if stage:
        conditions.append(ExamActivityLog.stage == stage)
    if status:
        conditions.append(ExamActivityLog.status == status)
    if hide_question_events:
        conditions.append(col(ExamActivityLog.action).notin_(
            ["QUESTION_APPROVED", "QUESTION_REJECTED", "QUESTION_EDITED", "QUESTION_STATUS_CHANGED"]
        ))
    if search and search.strip():
        like = f"%{search.strip().lower()}%"
        conditions.append(or_(
            func.lower(func.coalesce(ExamActivityLog.exam_label, "")).like(like),
            func.lower(ExamActivityLog.message).like(like),
            func.lower(func.coalesce(ExamActivityLog.actor_email, "")).like(like),
            func.lower(func.coalesce(ExamActivityLog.actor_name, "")).like(like),
        ))
    total = (await session.exec(select(func.count(ExamActivityLog.id)).where(*conditions))).one()
    rows = (await session.exec(
        select(ExamActivityLog).where(*conditions)
        .order_by(col(ExamActivityLog.created_at).desc(), col(ExamActivityLog.id).desc())
        .offset(offset).limit(limit)
    )).all()
    return {"total": int(total or 0), "items": [entry_to_dict(r) for r in rows]}


async def exam_journey(session: AsyncSession, exam_id: int) -> Optional[Dict[str, Any]]:
    """Where one paper stands on the way to students, step by step, with what is still to do."""
    from app.config.settings import get_settings
    from app.db.models.enums import QuestionStatus
    from app.db.models.hierarchy import Exam
    from app.db.models.pipeline_run import PipelineRun
    from app.db.models.question import Question
    from app.db.models.search_index import QuestionSimilarityList

    exam = await session.get(Exam, exam_id)
    if exam is None:
        return None

    async def first_log(*actions: str) -> Optional[str]:
        row = (await session.exec(
            select(ExamActivityLog.created_at)
            .where(ExamActivityLog.exam_id == exam_id, col(ExamActivityLog.action).in_(actions))
            .order_by(col(ExamActivityLog.created_at).desc()).limit(1)
        )).first()
        if row is None:
            return None
        return (row if row.tzinfo else row.replace(tzinfo=timezone.utc)).isoformat()

    def iso(dt: Optional[datetime]) -> Optional[str]:
        if dt is None:
            return None
        return (dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)).isoformat()

    runs = {r.pipeline_type: r for r in (await session.exec(
        select(PipelineRun).where(PipelineRun.exam_id == exam_id).order_by(col(PipelineRun.id))
    )).all()}
    status_counts = dict((await session.exec(
        select(Question.status, func.count(Question.id)).where(Question.exam_id == exam_id).group_by(Question.status)
    )).all())

    def count(status: QuestionStatus) -> int:
        return int(status_counts.get(status, 0) or status_counts.get(status.value, 0) or 0)

    n_questions = int(sum(int(v or 0) for v in status_counts.values()))
    published = count(QuestionStatus.PUBLISHED)
    pending = count(QuestionStatus.PENDING_HUMAN_REVIEW)
    rejected = count(QuestionStatus.REJECTED)
    exam_published = getattr(exam.status, "value", exam.status) == "PUBLISHED"
    steps: List[Dict[str, Any]] = []

    # 1. Upload
    steps.append({
        "key": "upload", "label": "PDF uploaded", "state": "done",
        "at": await first_log("PDF_UPLOADED") or iso(getattr(exam, "created_at", None)),
        "detail": (exam.pdf_path or "").replace("\\", "/").split("/")[-1] or None,
    })

    # 2. Extraction
    run = runs.get("DOCUMENT_EXTRACTION") or runs.get("QUESTION_EXTRACTION")
    run_status = (run.status if run else "") or ""
    if run_status in ("RUNNING", "PENDING", "QUEUED"):
        state = "running"
    elif run_status == "FAILED":
        state = "failed"
    elif run_status == "STOPPED":
        state = "stopped"
    elif n_questions > 0:
        state = "done"
    else:
        state = "pending"
    missing = int(getattr(exam, "missing_questions_count", 0) or 0)
    steps.append({
        "key": "extraction", "label": "Questions extracted", "state": state,
        "at": iso(run.completed_at) if run and run.completed_at else None,
        "detail": (f"{n_questions} question(s) extracted" + (f", {missing} missing from the paper" if missing else ""))
        if n_questions else (run.error_log[:300] if run and run.error_log and state == "failed" else None),
    })

    # 3. Review (every question approved)
    if n_questions == 0:
        state = "pending"
    elif published == n_questions:
        state = "done"
    elif published or rejected:
        state = "in_progress"
    else:
        state = "pending"
    steps.append({
        "key": "review", "label": "Questions approved", "state": state,
        "at": await first_log("ALL_QUESTIONS_APPROVED", "QUESTION_APPROVED") if state == "done" else None,
        "detail": f"{published} approved · {pending} waiting for review · {rejected} rejected" if n_questions else None,
        "todo": (f"Review the {pending + rejected} question(s) not yet approved in Question & Solution QA."
                 if n_questions and state != "done" else None),
    })

    # 4. Publish
    steps.append({
        "key": "publish", "label": "Paper published", "state": "done" if exam_published else "pending",
        "at": await first_log("EXAM_PUBLISHED") if exam_published else None,
        "detail": "Visible to students" if exam_published and exam.is_active else (
            "Published but switched off" if exam_published else None),
        "todo": None if exam_published else "Publish the paper once every question is approved.",
    })

    # 5. Translation
    settings = get_settings()
    t_run = runs.get("QUESTION_TRANSLATION")
    t_state, t_detail, t_todo = "pending", None, None
    if not getattr(settings, "ENABLE_TRANSLATION_PIPELINE", False):
        t_state, t_detail = "disabled", "Translation is switched off (ENABLE_TRANSLATION_PIPELINE)."
    elif t_run and t_run.status in ("RUNNING", "PENDING"):
        t_state, t_detail = "running", f"{round(t_run.progress_percent or 0)}% done"
    else:
        try:
            from app.services import translation_coverage_service
            cov = await translation_coverage_service.coverage(session)
            row = next((r for r in cov["exams"] if r["exam_id"] == exam_id), None)
            missing_texts = int(row["missing"]) if row else 0
            if n_questions == 0:
                t_state = "pending"
            elif missing_texts == 0:
                t_state, t_detail = "done", "Every question, option and explanation is translated."
            else:
                t_state = "failed" if t_run and t_run.status == "FAILED" else "pending"
                t_detail = f"{missing_texts} text(s) still to translate"
                t_todo = "Admin → Translations: check the estimate, then start a translation run for this paper."
        except Exception as err:
            logger.warning(f"Translation coverage for exam #{exam_id} unavailable: {err}")
            t_state = "unknown"
    steps.append({
        "key": "translation", "label": "Translated", "state": t_state,
        "at": iso(t_run.completed_at) if t_run and t_run.completed_at and t_state == "done" else None,
        "detail": t_detail, "todo": t_todo,
    })

    # 6. Vectors
    v_state, v_detail, v_todo = "pending", None, None
    try:
        from app.scripts.backfill_question_embeddings import fetch_question_candidates
        factory = lambda: AsyncSession(bind=session.bind, expire_on_commit=False)  # noqa: E731
        candidates = await fetch_question_candidates(exam_id=exam_id, session_factory=factory)
        to_do = sum(1 for c in candidates if not c["is_uptodate"])
        if n_questions == 0:
            v_state = "pending"
        elif to_do == 0:
            v_state, v_detail = "done", "Every question has its vectors."
        else:
            v_detail = f"{to_do} question(s) still need vectors"
            v_todo = "Similar Questions → 1. Vectors → Build vectors."
    except Exception as err:
        logger.warning(f"Vector status for exam #{exam_id} unavailable: {err}")
        v_state = "unknown"
    steps.append({
        "key": "vectors", "label": "Vectors built", "state": v_state,
        "at": await first_log("VECTORS_BUILT") if v_state == "done" else None,
        "detail": v_detail, "todo": v_todo,
    })

    # 7. Similar lists (only published questions get one)
    s_state, s_detail, s_todo = "pending", None, None
    try:
        from app.services.vector.search_index import current_versions
        versions = list(current_versions().keys())
        published_ids = list((await session.exec(
            select(Question.id).where(Question.exam_id == exam_id, Question.status == QuestionStatus.PUBLISHED)
        )).all())
        if not published_ids:
            s_detail = "Lists are made only for published questions."
        else:
            with_list = (await session.exec(
                select(func.count(func.distinct(QuestionSimilarityList.question_id)))
                .where(col(QuestionSimilarityList.question_id).in_(published_ids),
                       col(QuestionSimilarityList.algo_version).in_(versions))
            )).one() or 0
            if with_list >= len(published_ids):
                s_state = "done"
                s_detail = f"All {len(published_ids)} published question(s) have a stored similar list."
            else:
                s_state = "in_progress" if with_list else "pending"
                s_detail = f"{with_list} of {len(published_ids)} published question(s) have a stored similar list"
                s_todo = "Similar Questions → 2. Similar lists → Build similar lists (after vectors)."
    except Exception as err:
        logger.warning(f"Similar-list status for exam #{exam_id} unavailable: {err}")
        s_state = "unknown"
    steps.append({
        "key": "similar", "label": "Similar questions mapped", "state": s_state,
        "at": await first_log("SIMILAR_LISTS_BUILT") if s_state == "done" else None,
        "detail": s_detail, "todo": s_todo,
    })

    required = ("upload", "extraction", "review", "publish", "vectors", "similar")
    ready = all(s["state"] == "done" for s in steps if s["key"] in required)
    return {
        "exam": {
            "id": exam.id, "name": exam.name, "code": exam.code, "label": exam_label(exam),
            "status": getattr(exam.status, "value", exam.status), "is_active": bool(exam.is_active),
            "questions": n_questions,
        },
        "steps": steps,
        "ready": ready,
    }
