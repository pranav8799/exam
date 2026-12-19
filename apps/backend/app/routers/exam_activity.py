"""Admin → Upload & Exam Pipeline: the activity log of uploaded papers, and where each paper stands.

GET /admin/exam-activity                 every paper's events, newest first (filters, paging)
GET /admin/exam-activity/exams/{exam_id} one paper: its journey to students (step by step) and its events
"""
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlmodel.ext.asyncio.session import AsyncSession

from app.core.deps import require_admin_section
from app.db.models.user import User
from app.db.session import get_async_session
from app.services import exam_activity_service as activity

router = APIRouter(prefix="/admin/exam-activity", tags=["Admin: Paper activity log"])
can_view = require_admin_section("admin.upload", "admin.review")

Stage = Literal["upload", "extraction", "translation", "review", "publish", "vectors", "similar", "delete"]
Status = Literal["started", "success", "warning", "failed", "info"]


@router.get("", summary="Activity log of every uploaded paper")
async def list_paper_activity(
    exam_id: Optional[int] = Query(default=None, description="Only this paper"),
    stage: Optional[Stage] = Query(default=None),
    status: Optional[Status] = Query(default=None),
    q: Optional[str] = Query(default=None, max_length=200, description="Search paper name, message or person"),
    hide_question_events: bool = Query(default=False, description="Leave out per-question approve/reject/edit"),
    limit: int = Query(default=50, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    _: User = Depends(can_view),
    session: AsyncSession = Depends(get_async_session),
):
    return await activity.list_activity(
        session, exam_id=exam_id, stage=stage, status=status, search=q,
        hide_question_events=hide_question_events, limit=limit, offset=offset,
    )


@router.get("/exams/{exam_id}", summary="One paper: journey to students and activity log")
async def paper_activity(
    exam_id: int,
    limit: int = Query(default=200, ge=1, le=1000),
    _: User = Depends(can_view),
    session: AsyncSession = Depends(get_async_session),
):
    journey = await activity.exam_journey(session, exam_id)
    log = await activity.list_activity(session, exam_id=exam_id, limit=limit)
    if journey is None and log["total"] == 0:
        raise HTTPException(status_code=404, detail="Paper not found.")
    return {"journey": journey, **log}
