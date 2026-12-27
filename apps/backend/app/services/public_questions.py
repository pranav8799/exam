"""Published PYQs for the public, indexable question pages of the marketing site.

A question gets a public page only when the page would be useful by itself (see `_is_publishable`). Thin or
broken pages hurt the whole site in search, so everything else is left out of the list, the sitemap and the
detail endpoint alike.
"""
import re
from typing import Any, Optional

from sqlmodel import col, func, select
from sqlmodel.ext.asyncio.session import AsyncSession

from app.cache import build_cache_key, get_cache
from app.db.models import (
    Exam, ExamType, OptionTranslation, Question, QuestionExplanation, QuestionOption, QuestionTranslation,
    Subject, Subtopic, Topic,
)
from app.db.models.enums import ExamStatus, LanguageCode, QuestionSourceType, QuestionStatus
from app.pipeline.patterns import VISUAL_REFERENCE_PATTERN
from app.services.public_question_text import plain_text, question_markdown, solution_markdown

MIN_SOLUTION_CHARS = 150
RELATED_LIMIT = 6
CACHE_SECONDS = 600


async def get_active_exam_type(session: AsyncSession, code: str) -> Optional[ExamType]:
    return (await session.exec(
        select(ExamType).where(func.lower(ExamType.type) == code.strip().lower(), ExamType.is_active == True)  # noqa: E712
    )).first()


def _explains_first_statement_only(question_md: str, solution: str) -> bool:
    """Some solutions were cut after "... Statement 1 is correct." although the question has more statements."""
    return (
        re.search(r"^2\. ", question_md, re.MULTILINE) is not None
        and re.search(r"Statement 1\b[^.]{0,60}\.$", solution) is not None
        and re.search(r"\b(?:both|all|statements|2)\b", solution, re.IGNORECASE) is None
    )


def _is_publishable(question_md: str, solution_md: str, options: list[dict]) -> bool:
    solution = plain_text(solution_md)
    return (
        len(plain_text(question_md)) >= 15
        and len(options) >= 2
        and all(o["text"] for o in options)
        and sum(o["is_correct"] for o in options) == 1
        and len(solution) >= MIN_SOLUTION_CHARS
        # A solution that stops mid-sentence was cut during extraction
        and solution.rstrip("\"'”’)]").endswith((".", "!", "?"))
        and not _explains_first_statement_only(question_md, solution)
        # The question needs a figure we don't have (tables are part of the text)
        and ("|" in question_md or not VISUAL_REFERENCE_PATTERN.search(question_md))
    )


async def _load(session: AsyncSession, exam_type_id: int, question_id: Optional[int] = None) -> list[dict[str, Any]]:
    """Publishable questions of one exam type, newest paper first. Same papers as /public/exams/coverage."""
    conditions = [
        Exam.exam_type_id == exam_type_id,
        Exam.status == ExamStatus.PUBLISHED,
        col(Exam.is_mixed_bank).is_not(True),
        ~col(Exam.code).startswith("DYN_"),
        Question.status == QuestionStatus.PUBLISHED,
        Question.source_type == QuestionSourceType.PYQ,
        col(Question.is_complete).is_(True),
        col(Question.has_image).is_(False),
        col(Question.requires_human_review).is_(False),
    ]
    if question_id is not None:
        conditions.append(Question.id == question_id)

    year = func.coalesce(Question.source_year, Exam.source_year)
    rows = (await session.exec(
        select(
            Question.id, Question.question_number_in_paper, year, Question.subtopic_id, Question.updated_at,
            func.coalesce(Subject.name, Question.subject_raw), func.coalesce(Topic.name, Question.topic_raw),
            QuestionTranslation.question_text, QuestionExplanation.detailed_solution, QuestionExplanation.updated_at,
        )
        .join(Exam, Question.exam_id == Exam.id)
        .join(QuestionTranslation, (QuestionTranslation.question_id == Question.id)
              & (QuestionTranslation.language == LanguageCode.ENGLISH))
        .join(QuestionExplanation, (QuestionExplanation.question_id == Question.id)
              & (QuestionExplanation.language == LanguageCode.ENGLISH))
        .join(Subtopic, Subtopic.id == Question.subtopic_id, isouter=True)
        .join(Topic, Topic.id == Subtopic.topic_id, isouter=True)
        .join(Subject, Subject.id == Topic.subject_id, isouter=True)
        .where(*conditions)
        .order_by(year.desc(), Question.question_number_in_paper, Question.id)
    )).all()

    options: dict[int, list[dict]] = {}
    for qid, label, is_correct, text in (await session.exec(
        select(QuestionOption.question_id, QuestionOption.option_label, QuestionOption.is_correct, OptionTranslation.option_text)
        .join(Question, Question.id == QuestionOption.question_id)
        .join(Exam, Question.exam_id == Exam.id)
        .join(OptionTranslation, (OptionTranslation.option_id == QuestionOption.id)
              & (OptionTranslation.language == LanguageCode.ENGLISH), isouter=True)
        .where(*conditions)
        .order_by(QuestionOption.question_id, QuestionOption.display_order)
    )).all():
        options.setdefault(qid, []).append(
            {"label": label, "text": " ".join((text or "").split()), "is_correct": bool(is_correct)}
        )

    out, seen = [], set()
    for qid, number, y, subtopic_id, q_updated, subject, topic, text, solution, x_updated in rows:
        question_md, solution_md = question_markdown(text), solution_markdown(solution)
        opts = options.get(qid, [])
        if not _is_publishable(question_md, solution_md, opts):
            continue
        # The same question asked again would be a duplicate page: only its newest copy gets one
        fingerprint = (plain_text(question_md).lower(), tuple(sorted(o["text"].lower() for o in opts)))
        if fingerprint in seen:
            continue
        seen.add(fingerprint)
        out.append({
            "id": qid,
            "number": number,
            "year": y,
            "subject": (subject or "").strip() or None,
            "topic": (topic or "").strip() or None,
            "subtopic_id": subtopic_id,
            "updated_at": max(q_updated, x_updated).isoformat(),
            "title": plain_text(question_md),
            "question_md": question_md,
            "options": opts,
            "solution_md": solution_md,
        })
    return out


_SUMMARY_FIELDS = ("id", "number", "year", "subject", "topic", "subtopic_id", "updated_at", "title")


async def list_public_questions(session: AsyncSession, exam_type: ExamType) -> list[dict[str, Any]]:
    cache, key = get_cache(), build_cache_key("public:questions", exam_type.id)
    cached = await cache.get(key)
    if cached is not None:
        return cached
    items = [{k: q[k] for k in _SUMMARY_FIELDS} for q in await _load(session, exam_type.id)]
    await cache.set(key, items, ttl_seconds=CACHE_SECONDS)
    return items


async def get_public_question(session: AsyncSession, exam_type: ExamType, question_id: int) -> Optional[dict[str, Any]]:
    """One question with its answer, solution, neighbours in the paper and related PYQs. None = no public page."""
    items = await list_public_questions(session, exam_type)
    index = next((i for i, q in enumerate(items) if q["id"] == question_id), None)
    if index is None:
        return None
    # Read live, so a question unpublished since the list was cached is gone at once
    found = await _load(session, exam_type.id, question_id)
    if not found:
        return None
    question = found[0]

    same_year = [q for q in items if q["year"] == question["year"]]
    at = next(i for i, q in enumerate(same_year) if q["id"] == question_id)
    others = [q for q in items if q["id"] != question_id]
    related = [q for q in others if question["subtopic_id"] and q["subtopic_id"] == question["subtopic_id"]]
    taken = {q["id"] for q in related}
    related += [
        q for q in others
        if q["id"] not in taken and question["topic"] and (q["subject"], q["topic"]) == (question["subject"], question["topic"])
    ]
    return {
        **question,
        "previous": same_year[at - 1] if at > 0 else None,
        "next": same_year[at + 1] if at + 1 < len(same_year) else None,
        "related": related[:RELATED_LIMIT],
    }
