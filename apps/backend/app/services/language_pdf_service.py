"""Adds the Hindi or Marathi PDF of a paper to the English questions already extracted from it.

The PDF is matched to the English paper by question number and option letter, compared with it, and
saved as that language's rows (question_translations, option_translations, question_explanations). The
English text, answers, tags, review status and search vectors are never touched, and no AI is called.

Each language has one pipeline run per paper (LANGUAGE_PDF_HINDI, LANGUAGE_PDF_MARATHI):

    QUEUED    WAITING_FOR_ENGLISH_PAPER   the English paper is still being extracted; starts by itself after
    QUEUED    WAITING_FOR_WORKER
    RUNNING   READING_PDF / SAVING_QUESTIONS
    COMPLETED IMPORTED                    the report (problems per question) is in the activity log
    FAILED    ...                         error_log says why, in words for the admin
"""
import asyncio
import re
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy import update
from sqlmodel import col, func, select
from sqlmodel.ext.asyncio.session import AsyncSession

from app.config.logger import setup_logger
from app.core.languages import exam_language_code, get_active_translation_languages, get_language_info
from app.db.models import (
    Exam,
    LanguageCode,
    OptionTranslation,
    Question,
    QuestionOption,
    QuestionTranslation,
)
from app.db.models.exam_activity import ExamActivityLog
from app.db.models.explanation import QuestionExplanation
from app.db.models.pipeline_run import PipelineRun
from app.pipeline.language_paper import (
    TABLE_ISSUES,
    EnglishQuestion,
    LanguagePaperError,
    check_against_english,
    read_language_paper,
    table_rows,
)
from app.pipeline.patterns import extract_option_analysis_from_text
from app.pipeline.regex_question_parser import QuestionRecord
from app.pipeline.rich_format import correct_option_markdown, strip_markdown
from app.services import exam_activity_service as activity

logger = setup_logger("LanguagePdf")

# The reader understands Devanagari; other scripts would need their own labels and checks
READABLE_LANGUAGES = ("hi", "mr")
IMPORTED_ACTION = "LANGUAGE_PDF_IMPORTED"
_EXTRACTION_ACTIVE = ("QUEUED", "RUNNING", "PENDING", "PROCESSING", "INITIALIZING")


def language_choices() -> List[Dict[str, str]]:
    return [
        {"code": l.code, "name": l.name, "native_name": l.native_name}
        for l in get_active_translation_languages() if l.code in READABLE_LANGUAGES
    ]


def readable_language(value: Any) -> Optional[str]:
    code = exam_language_code(value)
    return code if code in READABLE_LANGUAGES else None


def run_type(code: str) -> str:
    return f"LANGUAGE_PDF_{get_language_info(code).enum_name}"


def storage_key(exam: Exam, code: str) -> str:
    return f"uploads/question_papers/{exam.code}/{exam.paper_set_code or 'SET_A'}/{exam.code}_{code}.pdf"


async def _set_run(session: AsyncSession, exam_id: int, code: str, status: str, step: str,
                   percent: float = 0.0, error: Optional[str] = None) -> PipelineRun:
    run = (await session.exec(
        select(PipelineRun).where(PipelineRun.exam_id == exam_id, PipelineRun.pipeline_type == run_type(code))
    )).first()
    if run is None:
        run = PipelineRun(exam_id=exam_id, pipeline_type=run_type(code))
    now = datetime.now(timezone.utc)
    if status == "QUEUED":
        run.started_at = now
    run.status, run.current_step, run.progress_percent, run.error_log = status, step, percent, error
    run.completed_at = now if status in ("COMPLETED", "FAILED") else None
    session.add(run)
    await session.commit()
    return run


async def english_paper_is_extracting(session: AsyncSession, exam_id: int) -> bool:
    status = (await session.exec(
        select(PipelineRun.status).where(
            PipelineRun.exam_id == exam_id, PipelineRun.pipeline_type == "DOCUMENT_EXTRACTION"
        ).order_by(col(PipelineRun.id).desc()).limit(1)
    )).first()
    return str(status or "").upper() in _EXTRACTION_ACTIVE


async def question_count(session: AsyncSession, exam_id: int) -> int:
    return int((await session.exec(select(func.count(Question.id)).where(Question.exam_id == exam_id))).one() or 0)


async def start_import(session: AsyncSession, exam: Exam, code: str, actor_id: Optional[int] = None) -> str:
    """Queues the import of an uploaded PDF. Returns "WAITING_FOR_ENGLISH_PAPER" or "STARTED"."""
    # Queued first, then the check: an extraction ending in between sees the queued run and imports it
    await _set_run(session, exam.id, code, "QUEUED", "WAITING_FOR_ENGLISH_PAPER")
    if await english_paper_is_extracting(session, exam.id):
        return "WAITING_FOR_ENGLISH_PAPER"
    await session.exec(
        update(PipelineRun)
        .where(col(PipelineRun.exam_id) == exam.id, col(PipelineRun.pipeline_type) == run_type(code),
               col(PipelineRun.status) == "QUEUED")
        .values(current_step="WAITING_FOR_WORKER")
    )
    await session.commit()

    from app.tasks.celery_app import has_active_celery_workers
    from app.tasks.exam_tasks import import_language_pdf_task

    if has_active_celery_workers():
        try:
            import_language_pdf_task.delay(exam.id, code, actor_id)
            return "STARTED"
        except Exception as err:
            logger.warning(f"Could not hand the {code} PDF of exam {exam.id} to a worker, importing here: {err}")
    task = asyncio.create_task(import_language_pdf(exam.id, code, actor_id))
    _running.add(task)
    task.add_done_callback(_running.discard)
    return "STARTED"


_running: set = set()  # keeps a reference, or the event loop may drop the task half way


async def import_waiting_pdfs(exam_id: Optional[int]) -> None:
    """Called when a paper's English extraction ends: imports the PDFs uploaded with it. Never raises."""
    if not exam_id:
        return
    try:
        from app.db.session import managed_async_session

        async with managed_async_session() as session:
            waiting = set((await session.exec(select(PipelineRun.pipeline_type).where(
                PipelineRun.exam_id == exam_id, PipelineRun.status == "QUEUED",
                col(PipelineRun.pipeline_type).like("LANGUAGE_PDF_%"),
            ))).all())
        for code in READABLE_LANGUAGES:
            if run_type(code) in waiting:
                await import_language_pdf(exam_id, code)
    except Exception as err:
        logger.error(f"Could not import the waiting language PDFs of exam {exam_id}: {err}", exc_info=True)


async def import_language_pdf(exam_id: int, code: str, actor_id: Optional[int] = None,
                              session_factory=None) -> Optional[Dict[str, Any]]:
    """Reads, checks and saves one queued PDF. Returns the report, or None when it failed or was already taken."""
    from app.db.session import managed_async_session
    from app.utils.pdf_utils import clear_pdf_cache, ensure_local_pdf

    factory = session_factory or managed_async_session
    language = get_language_info(code)
    try:
        async with factory() as session:
            # Only one worker takes a queued PDF
            taken = await session.exec(
                update(PipelineRun)
                .where(col(PipelineRun.exam_id) == exam_id, col(PipelineRun.pipeline_type) == run_type(code),
                       col(PipelineRun.status) == "QUEUED")
                .values(status="RUNNING", current_step="READING_PDF", progress_percent=10.0, error_log=None)
            )
            await session.commit()
            if not taken.rowcount:
                return None
            exam = await session.get(Exam, exam_id)
            key = storage_key(exam, code)

        clear_pdf_cache(key)  # the same key may hold an earlier upload on this machine
        local_pdf = await ensure_local_pdf(key)
        loop = asyncio.get_running_loop()
        paper = await loop.run_in_executor(None, read_language_paper, str(local_pdf), language.name)
        clear_pdf_cache(key)

        async with factory() as session:
            await _set_run(session, exam_id, code, "RUNNING", "SAVING_QUESTIONS", 70.0)
            report = await save_language_records(session, exam_id, code, paper.records)
            await _set_run(session, exam_id, code, "COMPLETED", "IMPORTED", 100.0)
        problems = report["issues"]
        errors = sum(1 for i in problems if i["level"] == "error")
        message = f"{language.name} PDF added to {report['saved_questions']} of {report['english_questions']} questions."
        if problems:
            message += f" {errors} problem(s) and {len(problems) - errors} point(s) to check in review."
        await activity.record(
            IMPORTED_ACTION, stage="translation", status=activity.WARNING if errors else activity.SUCCESS,
            message=message, exam_id=exam_id, actor_id=actor_id, details=report, session_factory=session_factory,
        )
        logger.info(f"[Exam {exam_id}] {message}")
        return report
    except Exception as err:
        # A LanguagePaperError is already worded for the admin; anything else is a fault on our side
        reason = str(err) if isinstance(err, LanguagePaperError) else (
            f"The {language.name} PDF could not be added ({type(err).__name__}). Nothing was changed. Try again."
        )
        logger.error(f"[Exam {exam_id}] {language.name} PDF import failed: {err}",
                     exc_info=not isinstance(err, LanguagePaperError))
        try:
            async with factory() as session:
                await _set_run(session, exam_id, code, "FAILED", "FAILED", 0.0, reason)
        except Exception as db_err:
            logger.error(f"[Exam {exam_id}] Could not record the failed {language.name} import: {db_err}")
        await activity.record(
            "LANGUAGE_PDF_FAILED", stage="translation", status=activity.FAILED, message=reason, exam_id=exam_id,
            actor_id=actor_id, details={"language": code, "error": f"{type(err).__name__}: {str(err)[:1000]}"},
            session_factory=session_factory,
        )
        return None


async def _english_questions(session: AsyncSession, exam_id: int) -> Tuple[
    Dict[int, EnglishQuestion], Dict[int, int], Dict[Tuple[int, str], QuestionOption]
]:
    """English content by question number, question ids by number, and options by (question id, letter)."""
    questions = (await session.exec(
        select(Question.id, Question.question_number_in_paper).where(Question.exam_id == exam_id)
    )).all()
    ids = {number: qid for qid, number in questions if number is not None}
    qids = list(ids.values())
    stems = dict((await session.exec(
        select(QuestionTranslation.question_id, QuestionTranslation.question_text).where(
            col(QuestionTranslation.question_id).in_(qids), QuestionTranslation.language == LanguageCode.ENGLISH)
    )).all())
    solutions = dict((await session.exec(
        select(QuestionExplanation.question_id, QuestionExplanation.detailed_solution).where(
            col(QuestionExplanation.question_id).in_(qids), QuestionExplanation.language == LanguageCode.ENGLISH)
    )).all())
    options: Dict[Tuple[int, str], QuestionOption] = {}
    texts: Dict[int, Dict[str, str]] = {}
    answers: Dict[int, str] = {}
    rows = await session.exec(
        select(QuestionOption, OptionTranslation.option_text)
        .outerjoin(OptionTranslation, (col(OptionTranslation.option_id) == col(QuestionOption.id))
                   & (col(OptionTranslation.language) == LanguageCode.ENGLISH))
        .where(col(QuestionOption.question_id).in_(qids))
    )
    for option, text in rows.all():
        letter = option.option_label.strip("(). ").upper()
        options[(option.question_id, letter)] = option
        texts.setdefault(option.question_id, {})[letter] = text or ""
        if option.is_correct:
            answers[option.question_id] = letter
    english = {
        number: EnglishQuestion(number, stems.get(qid) or "", texts.get(qid, {}), answers.get(qid, ""),
                                solutions.get(qid) or "")
        for number, qid in ids.items()
    }
    return english, ids, options


async def save_language_records(session: AsyncSession, exam_id: int, code: str,
                                records: List[QuestionRecord]) -> Dict[str, Any]:
    """Writes the language's rows for every matched question in one transaction and returns the report."""
    language = LanguageCode[get_language_info(code).enum_name]
    english, ids, options = await _english_questions(session, exam_id)
    if not english:
        raise LanguagePaperError("This paper has no English questions yet. Upload the English PDF first.")
    issues = check_against_english(records, english)

    qids = list(ids.values())
    option_ids = [o.id for o in options.values()]
    stems = {r.question_id: r for r in (await session.exec(select(QuestionTranslation).where(
        col(QuestionTranslation.question_id).in_(qids), QuestionTranslation.language == language))).all()}
    option_rows = {r.option_id: r for r in (await session.exec(select(OptionTranslation).where(
        col(OptionTranslation.option_id).in_(option_ids), OptionTranslation.language == language))).all()}
    explanations = {r.question_id: r for r in (await session.exec(select(QuestionExplanation).where(
        col(QuestionExplanation.question_id).in_(qids), QuestionExplanation.language == language))).all()}

    saved = {"questions": 0, "options": 0, "explanations": 0}
    touched: List[int] = []
    seen: set = set()
    now = datetime.now(timezone.utc)
    for rec in records:
        number = rec.question_number
        if number in seen or number not in english:
            continue
        seen.add(number)
        source, qid = english[number], ids[number]
        if source.answer and rec.answer_label and rec.answer_label != source.answer:
            # Most likely another question's text under this number: showing it would mislead students
            for issue in issues[number]:
                if issue["message"].startswith("The answer is"):
                    issue["message"] += " It was not saved: check that this is the same question."
            continue
        if rec.stem:
            row = stems.get(qid) or QuestionTranslation(question_id=qid, language=language, question_text="")
            row.question_text = rec.stem
            session.add(row)
            saved["questions"] += 1
        for letter, text in rec.options.items():
            option = options.get((qid, letter))
            if option is None or not text:
                continue
            row = option_rows.get(option.id) or OptionTranslation(option_id=option.id, language=language, option_text="")
            row.option_text = text
            row.distractor_analysis = (
                correct_option_markdown(rec.solution_text) if letter == source.answer
                else extract_option_analysis_from_text(strip_markdown(rec.solution_text), letter)
            ) or None
            session.add(row)
            saved["options"] += 1
        if rec.solution_text:
            row = explanations.get(qid) or QuestionExplanation(question_id=qid, language=language, detailed_solution="")
            row.detailed_solution = rec.solution_text
            row.common_mistake = rec.common_mistake
            row.common_traps_json = [rec.common_mistake] if rec.common_mistake else []
            row.updated_at = now
            session.add(row)
            saved["explanations"] += 1
        touched.append(qid)

    exam = await session.get(Exam, exam_id)
    if exam:
        exam.updated_at = now
        session.add(exam)
    await session.commit()
    await _forget_cached_text(exam_id, touched, language)
    return {
        "language": code,
        "english_questions": len(english),
        "questions_in_pdf": len({r.question_number for r in records}),
        "saved_questions": saved["questions"],
        "saved_options": saved["options"],
        "saved_explanations": saved["explanations"],
        "issues": [{"question": n, **issue} for n in sorted(issues) for issue in issues[n]],
    }


def _words(text: Optional[str]) -> str:
    """The text without its layout: spaces, bold marks, bullets and table lines."""
    return re.sub(r"[\s|*\\-]+", "", text or "")


async def repair_tables(exam_id: int, code: str, apply: bool = False, session_factory=None) -> Dict[str, List[int]]:
    """Puts back tables, or rows of them, that an earlier version of the reader lost, from the stored PDF.

    A question is rewritten only when its saved words are exactly the PDF's, so an admin's corrections
    stay. Returns question numbers: {"repaired": [...], "different_words": [...]}; without `apply`
    nothing is saved.
    """
    from app.db.session import managed_async_session
    from app.utils.pdf_utils import clear_pdf_cache, ensure_local_pdf

    factory = session_factory or managed_async_session
    info = get_language_info(code)
    language = LanguageCode[info.enum_name]
    async with factory() as session:
        key = storage_key(await session.get(Exam, exam_id), code)
    clear_pdf_cache(key)
    local_pdf = await ensure_local_pdf(key)
    paper = await asyncio.get_running_loop().run_in_executor(None, read_language_paper, str(local_pdf), info.name)
    clear_pdf_cache(key)

    with_tables = {}
    for rec in paper.records:
        if table_rows(rec.stem) or table_rows(rec.solution_text):
            with_tables.setdefault(rec.question_number, rec)
    result: Dict[str, List[int]] = {"repaired": [], "different_words": []}
    if not with_tables:
        return result

    async with factory() as session:
        ids = {qid: number for qid, number in (await session.exec(
            select(Question.id, Question.question_number_in_paper).where(
                Question.exam_id == exam_id, col(Question.question_number_in_paper).in_(list(with_tables)))
        )).all()}
        stems = (await session.exec(select(QuestionTranslation).where(
            col(QuestionTranslation.question_id).in_(list(ids)), QuestionTranslation.language == language))).all()
        explanations = (await session.exec(select(QuestionExplanation).where(
            col(QuestionExplanation.question_id).in_(list(ids)), QuestionExplanation.language == language))).all()
        changed, different = set(), set()
        for rows, column, source in ((stems, "question_text", "stem"), (explanations, "detailed_solution", "solution_text")):
            for row in rows:
                text, saved = getattr(with_tables[ids[row.question_id]], source), getattr(row, column)
                if not table_rows(text) or not saved or table_rows(saved) == table_rows(text):
                    continue
                if _words(text) != _words(saved):
                    different.add(row.question_id)
                    continue
                changed.add(row.question_id)
                if apply:
                    setattr(row, column, text)
                    session.add(row)
        if apply and changed:
            await _clear_table_issues(session, exam_id, code, {ids[q] for q in changed})
            await session.commit()
            await _forget_cached_text(exam_id, sorted(changed), language)
    result["repaired"] = sorted(ids[q] for q in changed)
    result["different_words"] = sorted(ids[q] for q in different)
    if apply and changed:
        message = f"{info.name}: tables put back in {len(changed)} question(s): {', '.join(map(str, result['repaired']))}."
        await activity.record("LANGUAGE_TABLES_REPAIRED", stage="translation", status=activity.SUCCESS, message=message,
                              exam_id=exam_id, details={"language": code, **result}, session_factory=session_factory)
    return result


async def _clear_table_issues(session: AsyncSession, exam_id: int, code: str, numbers: set) -> None:
    """Takes the lost tables of the repaired questions off the list shown in review (the last import's report)."""
    logs = (await session.exec(select(ExamActivityLog).where(
        ExamActivityLog.exam_id == exam_id, ExamActivityLog.action == IMPORTED_ACTION,
    ).order_by(col(ExamActivityLog.created_at).desc(), col(ExamActivityLog.id).desc()).limit(20))).all()
    log = next((l for l in logs if (l.details or {}).get("language") == code), None)
    if log:
        issues = [i for i in log.details.get("issues", [])
                  if not (i["question"] in numbers and i["message"].startswith(TABLE_ISSUES))]
        log.details = {**log.details, "issues": issues}
        session.add(log)


async def _forget_cached_text(exam_id: int, question_ids: List[int], language: LanguageCode) -> None:
    from app.cache import build_cache_key, get_cache, invalidate_exam_cache
    from app.config.settings import get_settings

    cache, prefix = get_cache(), get_settings().CACHE_KEY_PREFIX or "ep"
    try:
        for qid in question_ids:
            await cache.delete(build_cache_key("questions:solution", str(qid), language.value))
        for pattern in ("questions:detail*", "questions:list*", "questions:similar*"):
            await cache.delete_pattern(f"{prefix}:{pattern}")
        await invalidate_exam_cache(str(exam_id))
    except Exception as err:
        logger.warning(f"Could not clear cached text of exam {exam_id}: {err}")


async def import_status(session: AsyncSession, exam_id: int) -> List[Dict[str, Any]]:
    """For each language: the last run, its report, and how many questions have text in the language."""
    runs = {r.pipeline_type: r for r in (await session.exec(select(PipelineRun).where(
        PipelineRun.exam_id == exam_id, col(PipelineRun.pipeline_type).like("LANGUAGE_PDF_%")))).all()}
    logs = (await session.exec(select(ExamActivityLog).where(
        ExamActivityLog.exam_id == exam_id, ExamActivityLog.action == IMPORTED_ACTION,
    ).order_by(col(ExamActivityLog.created_at).desc(), col(ExamActivityLog.id).desc()).limit(20))).all()
    counts = {
        getattr(lang, "value", lang): int(n) for lang, n in (await session.exec(
            select(QuestionTranslation.language, func.count(QuestionTranslation.id))
            .join(Question, col(Question.id) == col(QuestionTranslation.question_id))
            .where(Question.exam_id == exam_id).group_by(QuestionTranslation.language)
        )).all()
    }
    out = []
    for choice in language_choices():
        code = choice["code"]
        run = runs.get(run_type(code))
        report = next((l.details for l in logs if (l.details or {}).get("language") == code), None)
        out.append({
            **choice,
            "questions_with_text": counts.get(get_language_info(code).enum_name, 0),
            "status": run.status if run else None,
            "step": run.current_step if run else None,
            "error": run.error_log if run and run.status == "FAILED" else None,
            "finished_at": run.completed_at.isoformat() if run and run.completed_at else None,
            "report": report if run and run.status == "COMPLETED" else None,
        })
    return out
