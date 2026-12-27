"""Public question pages (SEO): PYQs with answer and solution, one page per question on the marketing site."""
from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel
from sqlmodel.ext.asyncio.session import AsyncSession

from app.db.models import ExamType
from app.db.session import get_async_session
from app.services import public_questions as service

router = APIRouter(prefix="/public/exams/{code}/questions", tags=["Public — Questions"])


class PublicQuestionSummary(BaseModel):
    id: int
    number: int
    year: Optional[int]
    subject: Optional[str]
    topic: Optional[str]
    title: str  # the whole question as one line of plain text
    updated_at: datetime


class PublicQuestionList(BaseModel):
    items: list[PublicQuestionSummary]
    total: int


class PublicOption(BaseModel):
    label: str
    text: str
    is_correct: bool


class PublicQuestion(PublicQuestionSummary):
    question_md: str
    options: list[PublicOption]
    solution_md: str
    previous: Optional[PublicQuestionSummary]
    next: Optional[PublicQuestionSummary]
    related: list[PublicQuestionSummary]


async def _exam_type(code: str, session: AsyncSession = Depends(get_async_session)) -> ExamType:
    exam_type = await service.get_active_exam_type(session, code)
    if not exam_type:
        raise HTTPException(status_code=404, detail="Unknown exam")
    return exam_type


@router.get("", response_model=PublicQuestionList, summary="All PYQs of one exam that have a public page, newest paper first")
async def list_questions(
    response: Response, exam_type: ExamType = Depends(_exam_type), session: AsyncSession = Depends(get_async_session)
):
    response.headers["Cache-Control"] = "public, max-age=600"
    items = await service.list_public_questions(session, exam_type)
    return {"items": items, "total": len(items)}


@router.get("/{question_id}", response_model=PublicQuestion, summary="One PYQ with answer, solution and related questions")
async def get_question(
    question_id: int, response: Response,
    exam_type: ExamType = Depends(_exam_type), session: AsyncSession = Depends(get_async_session),
):
    question = await service.get_public_question(session, exam_type, question_id)
    if not question:
        raise HTTPException(status_code=404, detail="Question not found")
    response.headers["Cache-Control"] = "public, max-age=300"
    return question
