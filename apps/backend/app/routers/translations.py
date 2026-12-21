"""Admin -> Translations: the translation tracker, cost estimate and translation runs.

Translation is manual only. GET returns the tracker (what is uploaded, extracted, translated and left, per
paper and language, with the estimated cost and what translation has spent so far). An admin checks the
estimate (POST /estimate for a chosen scope) and starts a run (POST /runs), optionally with a spending cap.
One run at a time (409 otherwise); a run can be stopped (POST /runs/{id}/stop) and keeps its history.

Runs go to the translation worker (Celery, translation queue) when one is online, else they run in the API
process. Either way the run row holds the progress, the spend and the outcome.
"""
import asyncio
from typing import List, Literal, Optional, Set

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlmodel import col, select
from sqlmodel.ext.asyncio.session import AsyncSession

from app.config.logger import setup_logger
from app.core.deps import require_admin_section
from app.db.models import Exam
from app.db.models.ops import TranslationRun
from app.db.models.user import User
from app.db.session import get_async_session
from app.services import translation_backfill_service as backfill

logger = setup_logger("TranslationsAdmin")
router = APIRouter(prefix="/admin/translations", tags=["Admin: Translations"])
admin_only = require_admin_section("admin.translations")

# Keeps references to runs executing in this process (asyncio only keeps weak ones)
_running_tasks: Set[asyncio.Task] = set()


class ScopePayload(BaseModel):
    exam_ids: Optional[List[int]] = Field(default=None, description="Papers to translate; empty = every paper with work left")
    languages: Optional[List[str]] = Field(default=None, description='Language codes, e.g. ["hi", "mr"]; empty = all')
    parts: Literal["all", "questions", "explanations"] = Field(
        default="all", description='"questions": question, option and passage text; "explanations": explanations '
                                   'and option analyses; "all": both')


class StartRunPayload(ScopePayload):
    budget_inr: Optional[float] = Field(default=None, gt=0, description="Stop the run once it has spent this much (₹)")


@router.get("", summary="Translation tracker: coverage, what is left, estimate, spend, runs")
async def get_tracker(
    _admin: User = Depends(admin_only),
    session: AsyncSession = Depends(get_async_session),
):
    return await backfill.tracker(session)


@router.post("/estimate", summary="Estimated cost of translating a scope")
async def estimate(
    payload: ScopePayload,
    _admin: User = Depends(admin_only),
    session: AsyncSession = Depends(get_async_session),
):
    return await backfill.estimate_for(session, exam_ids=payload.exam_ids, languages=payload.languages,
                                       parts=payload.parts)


def _dispatch(run_id: int) -> str:
    """Translation worker when one is online, else this API process."""
    try:
        from app.tasks.celery_app import has_active_celery_workers
        if has_active_celery_workers():
            from app.tasks.translation_tasks import translation_run_task
            translation_run_task.delay(run_id)
            return "worker"
    except Exception as err:
        logger.warning(f"Could not hand translation run #{run_id} to the worker ({err}); running it in the API.")
    task = asyncio.create_task(backfill.TranslationRunner().execute(run_id))
    _running_tasks.add(task)
    task.add_done_callback(_running_tasks.discard)
    return "api"


@router.post("/runs", status_code=status.HTTP_202_ACCEPTED, summary="Start a translation run")
async def start_run(
    payload: StartRunPayload,
    admin: User = Depends(admin_only),
    session: AsyncSession = Depends(get_async_session),
):
    if payload.exam_ids:
        found = set((await session.exec(select(Exam.id).where(col(Exam.id).in_(payload.exam_ids)))).all())
        missing = [i for i in payload.exam_ids if i not in found]
        if missing:
            raise HTTPException(status_code=404, detail=f"Paper(s) not found: {missing}")
    runner = backfill.TranslationRunner()
    try:
        run = await runner.create_run(admin, exam_ids=payload.exam_ids, languages=payload.languages,
                                      parts=payload.parts, budget_inr=payload.budget_inr)
    except backfill.RunAlreadyActive as busy:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail={"message": str(busy), "run_id": busy.run_id})
    except backfill.TranslationDisabled as off:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(off))
    except ValueError as bad:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(bad))

    where = _dispatch(run.id)
    if payload.exam_ids:
        from app.services import exam_activity_service as activity
        for exam in (await session.exec(select(Exam).where(col(Exam.id).in_(payload.exam_ids)))).all():
            await activity.record(
                "TRANSLATION_QUEUED", stage="translation", status=activity.INFO, exam=exam, actor=admin,
                message=f"Included in translation run #{run.id}, started by an admin.",
                details={"trigger": "admin", "run_id": run.id, "parts": payload.parts}, session=session,
            )
    logger.info(f"Translation run #{run.id} started by user #{admin.id} ({where})")
    return {**backfill.run_to_dict(run), "executes_on": where}


@router.post("/runs/{run_id}/stop", summary="Stop a translation run")
async def stop_run(run_id: int, _admin: User = Depends(admin_only)):
    run = await backfill.TranslationRunner().request_stop(run_id)
    if run is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Run not found")
    return backfill.run_to_dict(run)


@router.get("/runs", summary="Translation run history")
async def list_runs(
    limit: int = Query(default=20, ge=1, le=100),
    _admin: User = Depends(admin_only),
    session: AsyncSession = Depends(get_async_session),
):
    runs = (await session.exec(select(TranslationRun).order_by(col(TranslationRun.id).desc()).limit(limit))).all()
    return [backfill.run_to_dict(r) for r in runs]


@router.get("/runs/{run_id}", summary="One translation run")
async def get_run(
    run_id: int,
    _admin: User = Depends(admin_only),
    session: AsyncSession = Depends(get_async_session),
):
    run = await session.get(TranslationRun, run_id)
    if run is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Run not found")
    return backfill.run_to_dict(run)
