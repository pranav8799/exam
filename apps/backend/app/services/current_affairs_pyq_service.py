"""PYQs for a current-affairs item, found by its three tags.

A Prelims Facts or Mains Analysis item is tagged Subject › Microtheme › Nano-Theme, which are the
PYQ bank's Subject › Topic › Subtopic. Questions are matched on all three names ("exact"). When no
published question has that exact combination, the questions of the same Subject › Microtheme are
offered instead ("microtheme"), and the student is told so. Names match when they are equal after
ignoring case, spacing, punctuation, dash style and "&" vs "and"; there is no fuzzy matching.
"""
from __future__ import annotations

import re
import time
from typing import Any, Dict, List, Optional, Tuple

from sqlmodel import col, or_, select
from sqlmodel.ext.asyncio.session import AsyncSession

from app.db.models.enums import QuestionStatus
from app.db.models.hierarchy import Subject, Subtopic, Topic
from app.db.models.hierarchy_link import QuestionHierarchyLink
from app.db.models.question import Question

MATCH_EXACT = "exact"
MATCH_MICROTHEME = "microtheme"
MATCH_NONE = "none"

_TAXONOMY_TTL = 600.0
_taxonomy_cache: Dict[str, Any] = {"at": 0.0, "rows": None}


def norm_tag(name: Optional[str]) -> str:
    if not name:
        return ""
    s = name.lower().replace("&", " and ")
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


async def _taxonomy(session: AsyncSession) -> List[Tuple[int, int, str, str, str]]:
    """(subtopic_id, topic_id, subject, topic, subtopic) for the whole syllabus, normalized; cached briefly."""
    now = time.monotonic()
    if _taxonomy_cache["rows"] is not None and now - _taxonomy_cache["at"] < _TAXONOMY_TTL:
        return _taxonomy_cache["rows"]
    stmt = (
        select(Subtopic.id, Topic.id, Subject.name, Topic.name, Subtopic.name)
        .join(Topic, Topic.id == Subtopic.topic_id)
        .join(Subject, Subject.id == Topic.subject_id)
    )
    rows = [(st_id, t_id, norm_tag(s), norm_tag(t), norm_tag(st)) for st_id, t_id, s, t, st in (await session.exec(stmt)).all()]
    _taxonomy_cache.update(at=now, rows=rows)
    return rows


def clear_taxonomy_cache() -> None:
    _taxonomy_cache.update(at=0.0, rows=None)


async def _published_questions(session: AsyncSession, subtopic_ids: List[int], limit: int) -> List[Question]:
    if not subtopic_ids:
        return []
    linked = select(QuestionHierarchyLink.question_id).where(col(QuestionHierarchyLink.subtopic_id).in_(subtopic_ids))
    stmt = (
        select(Question)
        .where(
            Question.status == QuestionStatus.PUBLISHED,
            or_(col(Question.subtopic_id).in_(subtopic_ids), col(Question.id).in_(linked)),
        )
        .order_by(col(Question.source_year).desc().nulls_last(), col(Question.id).desc())
        .limit(limit)
    )
    return list((await session.exec(stmt)).all())


async def find_tagged_pyqs(
    session: AsyncSession,
    subject: Optional[str],
    microtheme: Optional[str],
    nano_theme: Optional[str],
    limit: int = 50,
) -> Tuple[str, List[Question]]:
    s, m, n = norm_tag(subject), norm_tag(microtheme), norm_tag(nano_theme)
    if not (s and m):
        return MATCH_NONE, []
    rows = await _taxonomy(session)
    if n:
        exact = [r[0] for r in rows if r[2] == s and r[3] == m and r[4] == n]
        questions = await _published_questions(session, exact, limit)
        if questions:
            return MATCH_EXACT, questions
    wider = [r[0] for r in rows if r[2] == s and r[3] == m]
    questions = await _published_questions(session, wider, limit)
    if questions:
        return (MATCH_EXACT if not n else MATCH_MICROTHEME), questions
    return MATCH_NONE, []
