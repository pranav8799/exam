"""Public exam coverage for the marketing site: which exams have papers on the platform."""
from collections import defaultdict

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlmodel import col, func, select
from sqlmodel.ext.asyncio.session import AsyncSession

from app.db.models import Exam, ExamType, Question, QuestionHierarchyLink, Subject, Subtopic, Topic
from app.db.models.enums import ExamStatus, QuestionStatus
from app.db.session import get_async_session

router = APIRouter(prefix="/public/exams", tags=["Public — Exams"])


@router.get("/coverage", summary="Exams with published papers: paper count, years and questions")
async def exam_coverage(response: Response, session: AsyncSession = Depends(get_async_session)):
    """One entry per active exam type that has at least one published paper, most questions first.

    {"exams": [{"exam_type", "code", "papers", "years": [..], "first_year", "last_year", "questions"}], "total_questions": n}
    Subject-wise practice tests (codes DYN_*) and mixed question banks are not papers, so they don't count.
    """
    response.headers["Cache-Control"] = "public, max-age=600"
    rows = (await session.exec(
        select(
            ExamType.name,
            ExamType.type,
            Exam.id,
            Exam.source_year,
            func.count(Question.id),
        )
        .join(Exam, Exam.exam_type_id == ExamType.id)
        .join(Question, (Question.exam_id == Exam.id) & (Question.status == QuestionStatus.PUBLISHED), isouter=True)
        .where(
            ExamType.is_active == True,  # noqa: E712
            Exam.status == ExamStatus.PUBLISHED,
            col(Exam.is_mixed_bank).is_not(True),
            ~col(Exam.code).startswith("DYN_"),
        )
        .group_by(ExamType.name, ExamType.type, Exam.id, Exam.source_year)
    )).all()

    by_type: dict = {}
    for name, code, _exam_id, year, n_questions in rows:
        entry = by_type.setdefault(name, {"exam_type": name, "code": code, "papers": 0, "years": set(), "questions": 0})
        if not n_questions:
            continue  # a paper with nothing published yet isn't offered
        entry["papers"] += 1
        entry["questions"] += int(n_questions)
        if year:
            entry["years"].add(int(year))

    exams = []
    for e in by_type.values():
        if not e["papers"]:
            continue
        years = sorted(e["years"])
        exams.append({
            **e,
            "years": years,
            "first_year": years[0] if years else None,
            "last_year": years[-1] if years else None,
        })
    exams.sort(key=lambda e: -e["questions"])
    return {"exams": exams, "total_questions": sum(e["questions"] for e in exams)}


TOP_TOPICS = 30


@router.get("/{code}/pyq-analysis", summary="Year-wise, subject-wise and topic frequency of one exam's PYQs")
async def exam_pyq_analysis(code: str, response: Response, session: AsyncSession = Depends(get_async_session)):
    """For the marketing practice page of one exam type (`code` = exam_types.type, e.g. "capf").

    {"exam": {"name", "code"}, "papers", "total_questions",
     "years": [{"year", "questions"}],                          newest first
     "subjects": [{"name", "questions", "by_year": {year: n}}], most questions first
     "topics": [{"subject", "topic", "questions", "years": [..], "years_count"}]}
                 the TOP_TOPICS topics asked in the most years, then most questions
    Same papers as /coverage: published, active type, no subject-wise tests (DYN_*) or mixed banks.
    A question tagged with two topics counts once in each topic but once in its subject and year.
    """
    response.headers["Cache-Control"] = "public, max-age=600"
    exam_type = (await session.exec(
        select(ExamType).where(func.lower(ExamType.type) == code.strip().lower(), ExamType.is_active == True)  # noqa: E712
    )).first()
    if not exam_type:
        raise HTTPException(status_code=404, detail="Unknown exam")

    year_col = func.coalesce(Question.source_year, Exam.source_year)
    rows = (await session.exec(
        select(Question.id, Exam.id, year_col, Subject.name, Topic.name)
        .join(Exam, Question.exam_id == Exam.id)
        # Links often hold only the subtopic; its topic and subject follow from the syllabus tree.
        .join(QuestionHierarchyLink, QuestionHierarchyLink.question_id == Question.id, isouter=True)
        .join(
            Subtopic,
            Subtopic.id == func.coalesce(QuestionHierarchyLink.subtopic_id, Question.subtopic_id),
            isouter=True,
        )
        .join(Topic, Topic.id == func.coalesce(QuestionHierarchyLink.topic_id, Subtopic.topic_id), isouter=True)
        .join(Subject, Subject.id == func.coalesce(QuestionHierarchyLink.subject_id, Topic.subject_id), isouter=True)
        .where(
            Exam.exam_type_id == exam_type.id,
            Exam.status == ExamStatus.PUBLISHED,
            Question.status == QuestionStatus.PUBLISHED,
            col(Exam.is_mixed_bank).is_not(True),
            ~col(Exam.code).startswith("DYN_"),
        )
    )).all()

    papers: set = set()
    by_year: dict = defaultdict(set)
    by_subject: dict = defaultdict(lambda: defaultdict(set))
    by_topic: dict = defaultdict(lambda: defaultdict(set))
    for qid, exam_id, year, subject, topic in rows:
        papers.add(exam_id)
        y = int(year) if year else None
        if y:
            by_year[y].add(qid)
        subject = (subject or "").strip()
        topic = (topic or "").strip()
        if subject:
            by_subject[subject][y].add(qid)
            if topic:
                by_topic[(subject, topic)][y].add(qid)

    def total(per_year: dict) -> int:
        return len(set().union(*per_year.values())) if per_year else 0

    subjects = sorted(
        (
            {
                "name": name,
                "questions": total(per_year),
                "by_year": {str(y): len(ids) for y, ids in sorted(per_year.items()) if y},
            }
            for name, per_year in by_subject.items()
        ),
        key=lambda s: (-s["questions"], s["name"]),
    )
    topics = sorted(
        (
            {
                "subject": subject,
                "topic": topic,
                "questions": total(per_year),
                "years": sorted(y for y in per_year if y),
                "years_count": len([y for y in per_year if y]),
            }
            for (subject, topic), per_year in by_topic.items()
        ),
        key=lambda t: (-t["years_count"], -t["questions"], t["topic"]),
    )[:TOP_TOPICS]

    return {
        "exam": {"name": exam_type.name, "code": exam_type.type},
        "papers": len(papers),
        "total_questions": len({r[0] for r in rows}),
        "years": [{"year": y, "questions": len(ids)} for y, ids in sorted(by_year.items(), reverse=True)],
        "subjects": subjects,
        "topics": topics,
    }
