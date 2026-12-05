"""Data for the student charts.

- question_bank_by_subject: published questions per subject group (the dashboard "Questions" donut).
- question_answer_distribution: how every student answered one question (the "How others answered"
  bars and "got it right" donut shown in a test once the student submits their answer).
"""
from collections import Counter, defaultdict
from typing import Any, Dict

from sqlmodel import col, func, select
from sqlmodel.ext.asyncio.session import AsyncSession

from app.cache import build_cache_key, get_cache
from app.db.models import (
    ExamAttempt,
    ExamQuestionResponse,
    Question,
    QuestionHierarchyLink,
    QuestionOption,
    Subject,
    Subtopic,
    Topic,
)
from app.db.models.enums import AttemptStatus, QuestionStatus

FINISHED = (AttemptStatus.SUBMITTED, AttemptStatus.EVALUATED)
UNASSIGNED = "Unassigned"
MISC_GROUP = "Miscellaneous & General Knowledge"

# Papers name subjects many ways ("Modern History", "Arts and Culture", "Indian Economy"...); the donut
# shows them in these broad groups. First matching rule wins, so the order matters
# (e.g. "Human & Economic Geography" is Geography, "Environment & Ecology" is not Science).
SUBJECT_GROUPS = [
    ("International Relations & Global Affairs", r"international|foreign|global|diplomac"),
    ("Environment & Ecology", r"environment|ecolog|biodivers|climate"),
    ("Geography", r"geograph"),
    ("History & Culture", r"histor|\barts?\b|\bcultur|heritage"),  # \b keeps "Agriculture" out
    ("Polity & Governance", r"polity|governance|constitution|politic"),
    ("Economy", r"econom|agricultur|account|audit|insurance|bank|labour|labor|social security|financ|budget|commerce"),
    ("Science & Technology", r"scien|tech|physics|chemistry|biolog|computer|health|space"),
]


def subject_group(name: str) -> str:
    """The broad group a subject name falls in; Miscellaneous & General Knowledge when none match."""
    import re

    low = (name or "").lower()
    for group, pattern in SUBJECT_GROUPS:
        if re.search(pattern, low):
            return group
    return MISC_GROUP


async def question_bank_by_subject(session: AsyncSession) -> Dict[str, Any]:
    """Published questions per broad subject group, largest first.

    {"total": n, "subjects": [{"subject": group, "count": n, "members": [{"subject": name, "count": n}]}]}

    A question's subject comes from its own subtopic, else its first syllabus link, else the subject
    written on the paper; subject_group() then puts it in a broad group. Cached for 10 minutes.
    """
    cache = get_cache()
    key = build_cache_key("dashboard:qbank_subjects", "v2")
    hit = await cache.get(key)
    if isinstance(hit, dict) and "subjects" in hit:
        return hit

    rows = (await session.exec(
        select(Question.id, Question.subtopic_id, Question.subject_raw)
        .where(Question.status == QuestionStatus.PUBLISHED)
    )).all()

    subtopic_ids = {r.subtopic_id for r in rows if r.subtopic_id}
    subject_of_subtopic: Dict[int, str] = {}
    if subtopic_ids:
        for sid, name in (await session.exec(
            select(Subtopic.id, Subject.name)
            .join(Topic, Topic.id == Subtopic.topic_id)
            .join(Subject, Subject.id == Topic.subject_id)
            .where(col(Subtopic.id).in_(subtopic_ids))
        )).all():
            subject_of_subtopic[sid] = name

    unlinked = [r.id for r in rows if not (r.subtopic_id and r.subtopic_id in subject_of_subtopic)]
    subject_of_link: Dict[int, str] = {}
    if unlinked:
        for qid, name in (await session.exec(
            select(QuestionHierarchyLink.question_id, Subject.name)
            .join(Subtopic, Subtopic.id == QuestionHierarchyLink.subtopic_id)
            .join(Topic, Topic.id == Subtopic.topic_id)
            .join(Subject, Subject.id == Topic.subject_id)
            .where(col(QuestionHierarchyLink.question_id).in_(unlinked))
            .order_by(QuestionHierarchyLink.question_id, QuestionHierarchyLink.id)
        )).all():
            subject_of_link.setdefault(qid, name)

    counts: Counter = Counter()
    for r in rows:
        name = (
            subject_of_subtopic.get(r.subtopic_id)
            or subject_of_link.get(r.id)
            or (r.subject_raw or "").strip()
            or UNASSIGNED
        )
        counts[name.strip()] += 1

    groups: Dict[str, Counter] = defaultdict(Counter)
    for name, n in counts.items():
        groups[subject_group(name)][name] += n
    ranked = sorted(groups.items(), key=lambda kv: -sum(kv[1].values()))
    result = {
        "total": sum(counts.values()),
        "subjects": [
            {
                "subject": group,
                "count": sum(members.values()),
                "members": [{"subject": s, "count": n} for s, n in members.most_common()],
            }
            for group, members in ranked
        ],
    }
    await cache.set(key, result, ttl_seconds=600)
    return result


async def question_answer_distribution(session: AsyncSession, user_id: int, question_id: int) -> Dict[str, Any]:
    """How every student answered one question: the share picking each option and the share right.

    Counts picks from finished tests, answers revealed mid-test (practice mode) and the practice page.
    Only for a student who has answered the question themselves, so it never gives away an answer
    early; anyone else gets PermissionError.
    """
    from sqlalchemy import or_
    from app.db.models import PracticeAnswer

    counted_response = or_(col(ExamAttempt.status).in_(FINISHED), col(ExamQuestionResponse.answer_revealed).is_(True))

    answered_in_test = (await session.exec(
        select(ExamQuestionResponse.selected_option_id)
        .join(ExamAttempt, ExamAttempt.id == ExamQuestionResponse.attempt_id)
        .where(
            ExamAttempt.user_id == user_id,
            ExamQuestionResponse.question_id == question_id,
            col(ExamQuestionResponse.selected_option_id).is_not(None),
            counted_response,
        )
        .order_by(col(ExamQuestionResponse.id).desc())
        .limit(1)
    )).first()
    answered_in_practice = (await session.exec(
        select(PracticeAnswer.selected_option_id)
        .where(PracticeAnswer.user_id == user_id, PracticeAnswer.question_id == question_id)
        .order_by(col(PracticeAnswer.id).desc())
        .limit(1)
    )).first()
    if answered_in_test is None and answered_in_practice is None:
        raise PermissionError("Answer this question first to see how others answered it.")

    options = (await session.exec(
        select(QuestionOption).where(QuestionOption.question_id == question_id).order_by(QuestionOption.display_order)
    )).all()

    picks: Counter = Counter()
    for opt_id, n in (await session.exec(
        select(ExamQuestionResponse.selected_option_id, func.count())
        .join(ExamAttempt, ExamAttempt.id == ExamQuestionResponse.attempt_id)
        .where(
            ExamQuestionResponse.question_id == question_id,
            col(ExamQuestionResponse.selected_option_id).is_not(None),
            counted_response,
        )
        .group_by(ExamQuestionResponse.selected_option_id)
    )).all():
        picks[opt_id] += int(n)
    for opt_id, n in (await session.exec(
        select(PracticeAnswer.selected_option_id, func.count())
        .where(PracticeAnswer.question_id == question_id, col(PracticeAnswer.selected_option_id).is_not(None))
        .group_by(PracticeAnswer.selected_option_id)
    )).all():
        picks[opt_id] += int(n)

    answered = sum(picks[o.id] for o in options)
    correct = sum(picks[o.id] for o in options if o.is_correct)
    return {
        "question_id": str(question_id),
        "options": [
            {
                "label": o.option_label,
                "count": picks[o.id],
                "pct": round(picks[o.id] * 100 / answered) if answered else 0,
                "is_correct": o.is_correct,
            }
            for o in options
        ],
        "answered_count": answered,
        "correct_pct": round(correct * 100 / answered) if answered else None,
    }
