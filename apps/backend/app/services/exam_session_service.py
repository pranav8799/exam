import asyncio
import re
import uuid
from datetime import datetime, timezone
from typing import Optional, Dict, Any, List, Set, Tuple
from fastapi import HTTPException, status, BackgroundTasks
from sqlmodel import select, col, desc, func
from sqlmodel.ext.asyncio.session import AsyncSession

from app.db.models import (
    User,
    Exam,
    Question,
    QuestionOption,
    QuestionTranslation,
    OptionTranslation,
    QuestionExplanation,
    QuestionOptionReasoning,
    ExamAttempt,
    ExamQuestionResponse,
    Test,
    UserTestAttempt,
    UserQuestionResponse,
    QuestionSwitchLog,
    QuestionHierarchyLink,
    Subject,
    Topic,
    Subtopic,
    ExamType,
)
from app.db.models.enums import AttemptStatus, AttemptMode, QuestionResponseStatus, TestType, UserRole, QuestionSourceType, UserStatus, LanguageCode, QuestionStatus, ExamStatus, ConfidenceLevel, DifficultyLevel
from app.core.languages import parse_language
from app.schemas.exam_attempt import (
    StartExamRequest,
    StartExamResponse,
    SaveResponseRequest,
    SaveResponseResponse,
    RevealAnswerResponse,
    SubmitExamRequest,
    SubmitExamResponse,
    HeartbeatRequest,
    HeartbeatResponse,
    ExamStatusResponse,
    QuestionNavResponse,
    QuestionOut,
    OptionOut,
    NavigationMeta,
    ResponseState,
    QuestionPaletteItem,
    ResponseSummary,
    BatchSaveItem,
    BatchSaveResponseRequest,
    BatchSaveResponseAck,
    BatchStatusResponse,
)
from app.services.exam_json_builder import ExamJsonBuilder
from app.services.scoring import UPSC_MARKS, UPSC_NEGATIVE, awarded, question_marks
from app.engine.matrices.time_tiered_scoring import TimeTieredScoringStrategy
from app.engine.matrices.closeness_evaluator import ClosenessEvaluator
from app.engine.matrices.guessing_tendency import GuessingTendencyStrategy
from app.pipeline.patterns import extract_option_analysis_from_text, clean_correct_option_text
from app.engine.post_submission_pipeline import load_exam_solutions_data
from app.storage.factory import get_storage_provider
from app.config.logger import setup_logger

logger = setup_logger("ExamSessionService")

# In-memory fast batch tracker for async confirmation and client status verification
BATCH_TRACKER: Dict[str, Dict[str, Any]] = {}

_CANONICAL_EXAM_KEYWORDS = [
    (("upsc", "upsccse", "civil services", "upse"), "UPSC CSE"),
    (("mppsc",), "MPPSC"),
    (("bpsc",), "BPSC"),
    (("uppcs", "uppsc"), "UPPCS"),
    (("mpsc",), "MPSC"),
    (("ras", "rpsc"), "RPSC"),
    (("kpsc",), "KPSC"),
    (("wbcs", "wbpsc"), "WBPSC"),
    (("tnpsc",), "TNPSC"),
    (("ssc",), "SSC"),
]


def exam_type_code_label(raw: Optional[str], type_codes: Optional[Set[str]]) -> Optional[str]:
    """The exam type code a name starts with, upper-cased ("MPSCPRE (2024) - Set A" -> "MPSCPRE"), or None.

    Paper names lead with their type code (ExamTypeService._sync_exam_names keeps that true across code
    renames), so this follows the admin's current codes instead of a hard-coded keyword list.
    """
    if not raw or not type_codes:
        return None
    match = re.match(r"^([A-Za-z0-9_-]+)", str(raw).strip())
    if not match:
        return None
    token = match.group(1).lower()
    for candidate in (token, re.split(r"[-_]", token)[0]):
        if candidate in type_codes:
            if candidate in ("upsccse", "upsc"):
                return "UPSC CSE"
            return candidate.upper()
    return None


def exam_badge_label(raw: Optional[str], type_codes: Optional[Set[str]]) -> Optional[str]:
    """Short exam tag for a question card ("UPSC CSE", "MPSC", ...) from its paper name, or None without one."""
    if not raw:
        return None
    type_label = exam_type_code_label(raw, type_codes)
    if type_label:
        return type_label
    for known in ["MPPSC", "BPSC", "UPPCS", "MPSC", "SSC", "UPSC"]:
        if known.lower() in raw.lower():
            if known == "UPSC":
                return "UPSC CSE"
            return known
    return raw.split()[0] if raw.split() else None


async def load_exam_type_codes(session: AsyncSession) -> Set[str]:
    """Lower-cased codes of active exam types: the same set the public /exam-types list gives the frontend."""
    rows = (await session.exec(select(ExamType.type).where(col(ExamType.is_active).is_(True)))).all()
    return {str(t).lower() for t in rows if t}


def canonical_exam_name(raw: Optional[str], type_codes: Optional[Set[str]] = None) -> str:
    """Mirror of the frontend's extractCanonicalExamName, which builds the exam chips on the PYQ page.

    With type_codes, a name led by an exam type code is labelled by that code, and the legacy labels
    below ("UPSC CSE") collapse onto their type code ("UPSC CSE") so old links and defaults still match.
    """
    clean = str(raw or "").strip().lower()
    if any(k in clean for k in ("upsc", "upsccse", "civil services", "upse")):
        return "UPSC CSE"
    legacy = _legacy_exam_name(raw)
    code = exam_type_code_label(raw, type_codes) or exam_type_code_label(legacy, type_codes)
    if code and code.lower() in ("upsccse", "upsc"):
        return "UPSC CSE"
    return code or legacy


def _legacy_exam_name(raw: Optional[str]) -> str:
    if not raw:
        return "UPSC CSE"
    clean = str(raw).strip()
    lower = clean.lower()
    for keywords, name in _CANONICAL_EXAM_KEYWORDS:
        if any(k in lower for k in keywords):
            return name
    if clean == "State PSC":
        return clean
    stripped = clean
    for pattern in (
        r"\s*\(\d{4}\).*$", r"-\d{4}.*$", r"-prelims.*$", r"\s+prelims.*$", r"-mains.*$", r"\s+mains.*$",
        r"\s+set\s+[a-z0-9]+", r"-set_[a-z0-9]+", r"_set_[a-z0-9]+", r"-gs\d+.*$", r"\s+gs\s*paper.*$",
    ):
        stripped = re.sub(pattern, "", stripped, count=1, flags=re.IGNORECASE)
    stripped = stripped.strip()
    if not stripped or len(stripped) > 25 or "-" in stripped or "_" in stripped:
        return "UPSC CSE"
    return stripped.upper()


def _csv_filter(value: Optional[str]) -> List[str]:
    return [v.strip() for v in (value or "").split(",") if v.strip() and v.strip().lower() != "all"]


def _names_filter(value: Optional[str]) -> List[str]:
    """Syllabus names from a subject/topic/subtopic filter: one name, or several joined by ';;'.

    Not split on commas, because syllabus names can contain them ('Waves, Ocean Currents, Tides').
    """
    return [v.strip() for v in (value or "").split(";;") if v.strip() and v.strip().lower() != "all"]


def dynamic_exam_name(req: StartExamRequest) -> str:
    """Names a subject-wise test by what the student picked, e.g. 'Polity – Fundamental Rights · UPSC CSE (2021, 2022)'."""
    def _one(value: Optional[str]) -> Optional[str]:
        names = _names_filter(value)
        return ", ".join(names) if names else None

    subject = _one(req.dynamic_subject)
    focus = _one(req.dynamic_subtopic) or _one(req.dynamic_topic)
    subject_part = f"{subject} – {focus}" if subject and focus else (subject or "All Subjects")
    exam_part = ", ".join(_csv_filter(req.dynamic_exams)) or "All Exams"
    years = sorted(_csv_filter(req.dynamic_years))
    levels = [v.title() for v in _csv_filter(getattr(req, "dynamic_difficulty", None))]
    name = (
        f"{subject_part} · {exam_part}"
        + (f" ({', '.join(years)})" if years else "")
        + (f" · {'/'.join(levels)}" if levels else "")
    )
    return name if len(name) <= 200 else name[:199] + "…"


class ExamSessionService:
    """Service managing the active student exam-taking lifecycle."""

    def __init__(self, session: AsyncSession):
        self.session = session
        self.storage = get_storage_provider()

    async def start_exam(self, user_id: Any, req: Any = None) -> StartExamResponse:
        # Handle flexible positional argument order (user_id vs req)
        if isinstance(user_id, StartExamRequest) or hasattr(user_id, "exam_id"):
            req, user_id = user_id, req

        raw_exam_id = req.exam_id if hasattr(req, "exam_id") else req
        req_exam_str = str(raw_exam_id)
        is_dynamic = req_exam_str.lower() == "dynamic" or req_exam_str.startswith("DYN_")
        is_new_dynamic = req_exam_str.lower() == "dynamic"

        exam = None
        q_rows = []

        if is_dynamic:
            if req_exam_str.startswith("DYN_"):
                # It's an existing dynamic exam (retake or resume)
                exam_res = await self.session.exec(select(Exam).where(Exam.code == req_exam_str))
                exam = exam_res.first()
                if not exam:
                    raise HTTPException(status_code=404, detail="EXAM_NOT_FOUND: Exam does not exist.")
            else:
                # It's a new dynamic exam — pick its questions first so an empty filter never creates an exam
                q_rows = await self._select_dynamic_questions(req)
                if not q_rows:
                    raise HTTPException(
                        status_code=404,
                        detail="NO_QUESTIONS_MATCH: No published questions match the selected filters.",
                    )

                total_marks = (
                    await self.session.exec(select(func.sum(Question.marks)).where(col(Question.id).in_([r[0] for r in q_rows])))
                ).first()

                exam = Exam(
                    code=f"DYN_{user_id}_{int(datetime.now().timestamp())}_{uuid.uuid4().hex[:6]}",
                    name=dynamic_exam_name(req),
                    is_active=True,
                    status=ExamStatus.ARCHIVED,
                    total_duration_minutes=max(1, round(len(q_rows) * 1.2)),
                    total_questions=len(q_rows),
                    total_marks=float(total_marks or len(q_rows) * 2.0),
                    exam_type=QuestionSourceType.PYQ,
                )
                self.session.add(exam)
                await self.session.flush()
                req_exam_str = str(exam.code)
                req.exam_id = exam.code

        if not exam:
            try:
                parsed_id = int(req_exam_str)
                exam = await self.session.get(Exam, parsed_id)
            except (ValueError, TypeError):
                pass

        if not exam:
            exam_res = await self.session.exec(select(Exam).where(Exam.code == req_exam_str))
            exam = exam_res.first()

        if not exam:
            # Fallback to any active exam in DB
            exam_res = await self.session.exec(select(Exam).where(Exam.is_active == True))
            exam = exam_res.first()

        if not exam:
            raise HTTPException(status_code=404, detail="EXAM_NOT_FOUND: Exam does not exist.")
        if not exam.is_active:
            raise HTTPException(status_code=403, detail="EXAM_INACTIVE: This exam is currently inactive.")

        # A subject-wise exam reached by its numeric id (e.g. a Retake link) is still dynamic.
        if str(exam.code or "").startswith("DYN_"):
            is_dynamic = True

        # Ensure User record exists in DB
        u_obj = await self.session.get(User, user_id)
        if not u_obj:
            u_obj = User(
                id=user_id,
                email=f"candidate_{str(user_id)[:8]}@examplanner.ai",
                full_name="Candidate User",
                role=UserRole.STUDENT,
                status=UserStatus.ACTIVE,
            )
            self.session.add(u_obj)
            await self.session.flush()

        # Check for existing IN_PROGRESS attempt
        existing = await self.session.exec(
            select(ExamAttempt).where(
                ExamAttempt.user_id == user_id,
                ExamAttempt.exam_id == exam.id,
                ExamAttempt.status == AttemptStatus.IN_PROGRESS,
            )
        )
        existing_attempt = existing.first()
        if existing_attempt:
            if getattr(req, 'force_new', False):
                logger.info(f"User '{user_id}' requested force_new attempt. Abandoning attempt '{existing_attempt.id}'...")
                existing_attempt.status = AttemptStatus.ABANDONED
                await self.session.flush()
            else:
                logger.info(f"User '{user_id}' already has IN_PROGRESS attempt '{existing_attempt.id}'. Resuming...")
                status_res = await self.get_exam_status(existing_attempt.id, user_id)
                q_nav = await self.get_question(existing_attempt.id, user_id, status_res.current_question_index)

                return StartExamResponse(
                    attempt_id=str(existing_attempt.id),
                    exam_id=str(exam.code if exam.code.startswith("DYN_") else exam.id),
                    status=existing_attempt.status,
                    mode=existing_attempt.mode,
                    started_at=existing_attempt.started_at,
                    max_duration_seconds=existing_attempt.max_duration_seconds,
                    total_questions=existing_attempt.total_questions,
                    first_question=q_nav,
                    palette=status_res.palette,
                    questions_presigned_url=None,
                    questions_folder_url=None,
                    remaining_seconds=status_res.remaining_seconds,
                    current_question_index=status_res.current_question_index,
                    language=existing_attempt.language or "en",
                )

        # Save dynamic filters to report_metadata_json
        metadata = None
        if is_new_dynamic:
            metadata = {
                "dynamic_subject": getattr(req, "dynamic_subject", None) or "all",
                "dynamic_topic": getattr(req, "dynamic_topic", None) or "all",
                "dynamic_subtopic": getattr(req, "dynamic_subtopic", None) or "all",
                "dynamic_years": getattr(req, "dynamic_years", None) or "all",
                "dynamic_exams": getattr(req, "dynamic_exams", None) or "all",
                "dynamic_difficulty": getattr(req, "dynamic_difficulty", None) or "all",
            }
        elif is_dynamic:
            # Retake: replay the same question set and keep the original filters
            last_attempt_res = await self.session.exec(
                select(ExamAttempt).where(ExamAttempt.exam_id == exam.id, ExamAttempt.user_id == user_id).order_by(desc(ExamAttempt.id))
            )
            last_attempt = last_attempt_res.first()
            if last_attempt:
                metadata = last_attempt.report_metadata_json
                old_resp_res = await self.session.exec(
                    select(ExamQuestionResponse.question_id, ExamQuestionResponse.expected_time_seconds)
                    .where(ExamQuestionResponse.attempt_id == last_attempt.id)
                    .order_by(ExamQuestionResponse.id)
                )
                for i, r in enumerate(old_resp_res.all()):
                    q_rows.append((r.question_id, i + 1, r.expected_time_seconds))

        if not q_rows:
            if is_dynamic:
                raise HTTPException(
                    status_code=404,
                    detail="NO_QUESTIONS_MATCH: No published questions match the selected filters.",
                )
            else:
                q_stmt = (
                    select(Question.id, Question.question_number_in_paper, Question.expected_time_seconds)
                    .where(Question.exam_id == exam.id, Question.status == QuestionStatus.PUBLISHED)
                    .order_by(col(Question.question_number_in_paper))
                )
                q_res = await self.session.exec(q_stmt)
                q_rows = q_res.all()

        total_q_count = len(q_rows)
        if total_q_count == 0:
            total_q_count = exam.total_questions or exam.extracted_questions_count or 100

        duration_sec = (exam.total_duration_minutes or 120) * 60
        now_dt = datetime.now(timezone.utc)

        # Create ExamAttempt
        attempt = ExamAttempt(
            user_id=user_id,
            exam_id=exam.id,
            mode=req.mode,
            language=req.language or "en",
            status=AttemptStatus.IN_PROGRESS,
            started_at=now_dt,
            max_duration_seconds=duration_sec,
            total_questions=total_q_count,
            current_question_index=1,
            report_metadata_json=metadata if is_dynamic else None
        )
        self.session.add(attempt)

        # Create or fetch linked Test
        test_res = await self.session.exec(select(Test).where(Test.id == exam.id))
        test_obj = test_res.first()
        if not test_obj:
            t_type = TestType.PYQ if "PYQ" in str(exam.exam_type).upper() or "PYQ" in exam.code.upper() else TestType.MOCK
            test_obj = Test(
                id=exam.id,
                title=exam.name,
                test_type=t_type,
                total_questions=total_q_count,
                duration_minutes=exam.total_duration_minutes or 120,
            )
            self.session.add(test_obj)

        # Create UserTestAttempt
        user_test_attempt = UserTestAttempt(
            user_id=user_id,
            test_id=test_obj.id,
            exam_attempt_id=attempt.id,
            status=attempt.status,
            mode=attempt.mode,
            started_at=now_dt,
        )
        self.session.add(user_test_attempt)
        await self.session.commit()

        # Fast Bulk Pre-creation of ExamQuestionResponse and UserQuestionResponse rows
        exam_responses = []
        palette_items = []
        for index, row in enumerate(q_rows, 1):
            q_id = row[0] if isinstance(row, (tuple, list)) else row.id
            q_num = row[1] if isinstance(row, (tuple, list)) else (row.question_number_in_paper or index)
            exp_time = row[2] if isinstance(row, (tuple, list)) else (row.expected_time_seconds or 60.0)

            status_val = QuestionResponseStatus.VISITED if index == 1 else QuestionResponseStatus.UNVISITED
            resp = ExamQuestionResponse(
                attempt_id=attempt.id,
                question_id=q_id,
                question_status=status_val,
                expected_time_seconds=float(exp_time or 60.0),
                visited_count=1 if index == 1 else 0,
            )
            exam_responses.append(resp)
            palette_items.append(
                QuestionPaletteItem(
                    question_number=q_num or index,
                    question_id=str(q_id),
                    question_status=status_val,
                )
            )

        self.session.add_all(exam_responses)
        await self.session.commit()
        
        # We need to fetch the first question again correctly
        status_res = await self.get_exam_status(attempt.id, user_id)
        q_nav = await self.get_question(attempt.id, user_id, 1)

        return StartExamResponse(
            attempt_id=str(attempt.id),
            exam_id=str(exam.code if exam.code.startswith("DYN_") else exam.id),
            status=attempt.status,
            mode=attempt.mode,
            started_at=attempt.started_at,
            max_duration_seconds=attempt.max_duration_seconds,
            total_questions=total_q_count,
            first_question=q_nav,
            palette=palette_items,
            questions_presigned_url=None,
            questions_folder_url=None,
            language=attempt.language,
        )

    def _build_question_nav_response(
        self,
        q_item: Dict[str, Any],
        nav_current: int,
        nav_total: int,
        resp: Optional[ExamQuestionResponse],
        language: Optional[str] = "ENGLISH",
        presigned_url: Optional[str] = None,
    ) -> QuestionNavResponse:
        raw_opts = q_item.get("options", [])
        opts_out = []
        for idx, o in enumerate(raw_opts, 1):
            if isinstance(o, dict):
                opts_out.append(
                    OptionOut(
                        option_id=str(o.get("option_id") or o.get("id") or idx),
                        option_label=o.get("option_label") or o.get("label") or chr(64 + idx),
                        text=o.get("text") or o.get("option_text") or f"Option {chr(64 + idx)}",
                        display_order=o.get("display_order") or idx,
                        translations=o.get("translations"),
                        text_hindi=o.get("text_hindi") or o.get("option_text_hindi"),
                    )
                )
            elif isinstance(o, str):
                opts_out.append(
                    OptionOut(
                        option_id=str(idx),
                        option_label=chr(64 + idx),
                        text=o,
                        display_order=idx,
                    )
                )

        q_id_val = str(q_item.get("question_id") or (resp.question_id if resp else nav_current))

        q_out = QuestionOut(
            question_id=q_id_val,
            question_number=q_item.get("question_number") or nav_current,
            text=q_item.get("text") or q_item.get("question_text") or "",
            options=opts_out,
            subject=q_item.get("subject", "General Knowledge"),
            topic=q_item.get("topic", "General Studies"),
            subtopic=q_item.get("subtopic", "Core Concepts"),
            difficulty=q_item.get("difficulty", "MEDIUM"),
            marks=float(q_item.get("marks", 2.0)),
            negative_marks=float(q_item.get("negative_marks", 0.66)),
            expected_time_seconds=int(q_item.get("expected_time_seconds", 60)),
            section_code=q_item.get("section_code", "DEFAULT"),
            has_image=bool(q_item.get("has_image", False)),
            assets=q_item.get("assets", []),
            passage_text=q_item.get("passage_text") or q_item.get("passage"),
            translations=q_item.get("translations"),
            passage_translations=q_item.get("passage_translations"),
            text_hindi=q_item.get("text_hindi") or q_item.get("question_text_hindi"),
            passage_text_hindi=q_item.get("passage_text_hindi"),
            exam_name=q_item.get("exam_name"),
            source_year=q_item.get("source_year"),
        )

        nav_meta = NavigationMeta(
            current=nav_current,
            total=nav_total,
            has_next=nav_current < nav_total,
            has_prev=nav_current > 1,
        )

        resp_state = ResponseState(
            selected_option_id=str(resp.selected_option_id) if (resp and resp.selected_option_id is not None) else None,
            is_marked_for_review=resp.is_marked_for_review if resp else False,
            time_spent_seconds=resp.time_taken_seconds if resp else 0.0,
            question_status=resp.question_status if resp else QuestionResponseStatus.UNVISITED,
            answer_revealed=resp.answer_revealed if resp else False,
            confidence_level=resp.confidence_level if resp else None,
            answer_round=resp.answer_round if resp else None,
        )

        return QuestionNavResponse(
            question=q_out,
            navigation=nav_meta,
            response_state=resp_state,
            presigned_url=presigned_url,
        )

    async def get_question(
        self,
        attempt_id: int | str,
        user_id: int,
        question_number: int,
        language: Optional[str] = "ENGLISH",
    ) -> QuestionNavResponse:
        """
        Fetches a single question by its 1-indexed position within the attempt.
        Uses ExamQuestionResponse rows to look up the correct question_id —
        this works for both static PYQ exams and dynamic subject-wise exams
        (where questions may belong to different source exams).
        """
        attempt = await self._get_attempt_safe(attempt_id, user_id)
        # The language is fixed for the attempt; a different ?language= can't switch it mid-test
        language = attempt.language or "en"
        exam = await self.session.get(Exam, attempt.exam_id)
        if not exam:
            raise HTTPException(status_code=404, detail="EXAM_NOT_FOUND: Associated exam not found.")

        total_q = attempt.total_questions or exam.total_questions or 0

        # Get the nth response row (1-indexed) — this is the source of truth for question ordering
        resp_stmt = (
            select(ExamQuestionResponse)
            .where(ExamQuestionResponse.attempt_id == attempt.id)
            .order_by(col(ExamQuestionResponse.id))
            .offset(question_number - 1)
            .limit(1)
        )
        resp_res = await self.session.exec(resp_stmt)
        resp = resp_res.first()

        if not resp:
            raise HTTPException(status_code=404, detail="QUESTION_NOT_FOUND: Question not found for this attempt.")

        # Fetch the question by ID (works for both dynamic and static exams)
        question = await self.session.get(Question, resp.question_id)
        if not question:
            raise HTTPException(status_code=404, detail="QUESTION_NOT_FOUND: Question record missing.")

        from app.services.exam_json_builder import ExamJsonBuilder
        builder = ExamJsonBuilder(self.session)
        preloaded = await builder.preload_batch_question_data(
            [question], include_solution_data=False, target_language=language
        )
        q_card, _ = await builder.build_single_question_cards(
            question, preloaded=preloaded, include_solution_data=False, target_language=language
        )
        if str(exam.code or "").startswith("DYN_"):
            # A subject-wise test numbers questions by position, not by their number in the source paper
            q_card["question_number"] = question_number

        return self._build_question_nav_response(
            q_item=q_card,
            nav_current=question_number,
            nav_total=total_q,
            resp=resp,
            language=language,
        )

    async def get_all_questions_bulk(
        self,
        attempt_id: int | str,
        user_id: int,
        language: Optional[str] = "ENGLISH",
        offset: int = 0,
        limit: Optional[int] = None,
    ) -> Dict[str, Any]:
        """
        Loads questions for an attempt in bulk (supports chunking via offset & limit).
        Checks master JSON -> folder JSONs -> dynamic DB fallback via ExamJsonBuilder.
        Synchronizes all question and option IDs with the database BigInt IDs.
        """
        attempt = await self._get_attempt_safe(attempt_id, user_id)
        language = attempt.language or "en"
        exam = await self.session.get(Exam, attempt.exam_id)
        if not exam:
            raise HTTPException(
                status_code=404, detail="EXAM_NOT_FOUND: Associated exam not found."
            )

        # 1. Direct High-Performance Database Query (Loads questions for the exam without solutions)
        from app.services.exam_json_builder import ExamJsonBuilder
        builder = ExamJsonBuilder(self.session)

        is_dynamic = str(exam.code or "").startswith("DYN_")
        if is_dynamic:
            # Subject-wise questions belong to other exams; the attempt's own response rows define the set and order.
            stmt = (
                select(ExamQuestionResponse.question_id)
                .where(ExamQuestionResponse.attempt_id == attempt.id)
                .order_by(col(ExamQuestionResponse.id))
            )
        else:
            stmt = (
                select(Question)
                .where(Question.exam_id == exam.id, Question.status != QuestionStatus.REJECTED)
                .order_by(col(Question.question_number_in_paper))
            )
        if offset and offset > 0:
            stmt = stmt.offset(offset)
        if limit is not None and limit > 0:
            stmt = stmt.limit(limit)

        res = await self.session.exec(stmt)
        questions = res.all()
        if is_dynamic and questions:
            by_id = {q.id: q for q in (await self.session.exec(select(Question).where(col(Question.id).in_(questions)))).all()}
            questions = [by_id[q_id] for q_id in questions if q_id in by_id]

        if questions:
            preloaded_data = await builder.preload_batch_question_data(
                questions, include_solution_data=False, target_language=language
            )
            questions_payload = []
            for position, q in enumerate(questions, (offset or 0) + 1):
                # q_card contains question text, metadata, and options WITHOUT is_correct or solutions
                q_card, _ = await builder.build_single_question_cards(
                    q, preloaded=preloaded_data, include_solution_data=False, target_language=language
                )
                if is_dynamic:
                    q_card["question_number"] = position
                questions_payload.append(q_card)

            total_count = attempt.total_questions or exam.total_questions or len(questions_payload)
            return {
                "exam_id": str(exam.id),
                "exam_code": exam.code,
                "total_questions": total_count,
                "offset": offset,
                "limit": limit,
                "questions": questions_payload,
            }

        # --- S3 Storage Fallback Logic Commented Out (PostgreSQL DB is used as single source of truth) ---
        # q_json_path = exam.questions_json_path or f"exams/{exam.code}/exam_questions.json"
        # try:
        #     if await self.storage.exists(q_json_path):
        #         doc = await self.storage.download_json(q_json_path)
        #         if doc and doc.get("questions"):
        #             doc["questions"] = _sync_question_ids(doc["questions"])
        #             return doc
        # except Exception as err:
        #     logger.debug(f"Master questions json load failed: {err}")
        #
        # paper_set = exam.paper_set_code or "SET_A"
        # clean_set = str(paper_set).strip().lower().replace("_", "-")
        # q_folder = exam.questions_json_folder_path or f"artifacts/{exam.code}/{clean_set}/json/questions"
        # alt_q_folder = f"exams/{exam.code}/questions"
        # try:
        #     q_count = attempt.total_questions or exam.total_questions or 100
        #     async def _fetch_single_q(q_num: int):
        #         for q_prefix in [q_folder, alt_q_folder]:
        #             for pattern in [f"Q{q_num:03d}.json", f"Q{q_num:03d} Question.json", f"Q{q_num}.json"]:
        #                 q_file = f"{q_prefix.rstrip('/')}/{pattern}"
        #                 try:
        #                     if await self.storage.exists(q_file):
        #                         q_data = await self.storage.download_json(q_file)
        #                         if q_data and isinstance(q_data, dict):
        #                             q_data["question_number"] = q_data.get("question_number") or q_num
        #                             q_data["text"] = q_data.get("text") or q_data.get("question_text")
        #                             return q_data
        #                 except Exception:
        #                     pass
        #         return None
        #
        #     q_tasks = [_fetch_single_q(i) for i in range(1, q_count + 1)]
        #     q_results = await asyncio.gather(*q_tasks, return_exceptions=True)
        #     q_list = [r for r in q_results if isinstance(r, dict) and r]
        #     if q_list:
        #         q_list = _sync_question_ids(q_list)
        #         return {
        #             "exam_id": str(exam.id),
        #             "exam_code": exam.code,
        #             "total_questions": len(q_list),
        #             "questions": q_list,
        #         }
        # except Exception as err:
        #     logger.debug(f"Folder questions load failed: {err}")

        return {
            "exam_id": str(exam.id),
            "exam_code": exam.code,
            "total_questions": 0,
            "questions": [],
        }

    async def _answer_quota(self, user_id: int) -> Optional[int]:
        """Free test answers the user has left (one-time, never resets); None with a paid plan."""
        from app.services.free_plan import TESTS, remaining

        user = await self.session.get(User, user_id)
        return await remaining(self.session, user, TESTS) if user else None

    async def save_response(
        self, attempt_id: int | str, user_id: int, req: SaveResponseRequest
    ) -> SaveResponseResponse:
        attempt = await self._get_attempt_safe(attempt_id, user_id)
        if attempt.status != AttemptStatus.IN_PROGRESS:
            raise HTTPException(
                status_code=403, detail="ATTEMPT_ALREADY_SUBMITTED: Attempt is no longer in progress."
            )

        # Resolve question_id safely
        q_id = None
        if req.question_id is not None:
            try:
                q_id = int(req.question_id)
            except (ValueError, TypeError):
                q_id = None

        # Resolve selected_option_id safely
        opt_id = None
        if req.selected_option_id is not None:
            try:
                opt_id = int(req.selected_option_id)
            except (ValueError, TypeError):
                opt_id = None

        resp = None
        if q_id is not None:
            r_stmt = select(ExamQuestionResponse).where(
                ExamQuestionResponse.attempt_id == attempt.id,
                ExamQuestionResponse.question_id == q_id,
            )
            r_res = await self.session.exec(r_stmt)
            resp = r_res.first()

        if not resp:
            all_res = await self.session.exec(
                select(ExamQuestionResponse)
                .where(ExamQuestionResponse.attempt_id == attempt.id)
                .order_by(col(ExamQuestionResponse.created_at).asc(), col(ExamQuestionResponse.id).asc())
            )
            all_responses = all_res.all()
            if 1 <= attempt.current_question_index <= len(all_responses):
                resp = all_responses[attempt.current_question_index - 1]
            elif all_responses:
                resp = all_responses[0]

        if not resp:
            raise HTTPException(
                status_code=422, detail="INVALID_QUESTION_ID: Question does not belong to this exam attempt."
            )

        # If opt_id is still None but selected_option_id string (e.g. 'A', 'B', 'C', 'D') was sent
        if opt_id is None and req.selected_option_id is not None and resp.question_id:
            lbl_str = str(req.selected_option_id).strip().upper()
            if len(lbl_str) <= 2:
                opt_obj = (await self.session.exec(
                    select(QuestionOption).where(
                        QuestionOption.question_id == resp.question_id,
                        QuestionOption.option_label == lbl_str,
                    )
                )).first()
                if opt_obj:
                    opt_id = opt_obj.id

        prev_opt_id = resp.selected_option_id

        # A question counts toward the free test questions the first time it's answered;
        # changing or re-giving an answer later is free.
        is_new_answer = req.selected_option_id is not None and resp.selected_option_id is None and resp.answered_at is None
        if is_new_answer:
            remaining = await self._answer_quota(user_id)
            if remaining is not None and remaining <= 0:
                from app.services.free_plan import TESTS, quota_error
                raise quota_error(TESTS)

        # Update options and tracking
        if req.selected_option_id is not None:
            if resp.selected_option_id is None:
                resp.initial_option_id = opt_id
                resp.selected_option_id = opt_id
            elif resp.selected_option_id != opt_id:
                resp.selected_option_id = opt_id
                resp.is_switched = True
                resp.option_switch_count += 1
        else:
            resp.selected_option_id = None

        if is_new_answer and resp.selected_option_id is not None:
            resp.answered_at = datetime.now(timezone.utc)

        resp.is_marked_for_review = req.is_marked_for_review
        resp.time_taken_seconds = max(0.0, req.time_spent_seconds)
        # Confidence only means something for an answered question
        resp.confidence_level = (
            req.confidence_level.value if (req.confidence_level and resp.selected_option_id is not None) else None
        )
        # Round is fixed by the first answer; later option changes keep it
        if resp.selected_option_id is None:
            resp.answer_round = None
        elif prev_opt_id is None or resp.answer_round is None:
            resp.answer_round = req.answer_round
        if req.option_switch_count > resp.option_switch_count:
            resp.option_switch_count = req.option_switch_count

        # Compute status
        if resp.selected_option_id is not None:
            resp.question_status = (
                QuestionResponseStatus.ANSWERED_AND_MARKED
                if req.is_marked_for_review
                else QuestionResponseStatus.ANSWERED
            )
        else:
            resp.question_status = (
                QuestionResponseStatus.MARKED_FOR_REVIEW
                if req.is_marked_for_review
                else QuestionResponseStatus.VISITED
            )

        # Real-time scoring and closeness evaluation for visited question
        try:
            exam_obj = await self.session.get(Exam, attempt.exam_id)
            if exam_obj and resp.selected_option_id:
                sol_doc = await load_exam_solutions_data(exam_obj, self.session, self.storage)
                sol_list = sol_doc.get("questions", [])
                sol_map = {str(s.get("question_id")): s for s in sol_list if "question_id" in s}
                sol_num_map = {int(s["question_number"]): s for s in sol_list if s.get("question_number") is not None}
                
                q_sol = sol_map.get(str(resp.question_id))
                if not q_sol and resp.question_id:
                    q_model = await self.session.get(Question, resp.question_id)
                    if q_model and q_model.question_number_in_paper:
                        q_sol = sol_num_map.get(int(q_model.question_number_in_paper))

                if q_sol:
                    correct_opt_id = q_sol.get("correct_option_id")
                    is_corr = str(resp.selected_option_id) == str(correct_opt_id) if correct_opt_id else False
                    distractors = q_sol.get("distractor_scores", {})
                    user_dist = distractors.get(str(resp.selected_option_id), {})
                    c_score = float(user_dist.get("closeness_score", 1.0 if is_corr else 0.0))

                    resp.is_correct = is_corr
                    resp.closeness_score_awarded = c_score

                    irt_p = q_sol.get("irt_params", {"a": 1.5, "b": 0.0, "c": 0.25})
                    resp.gti_item_score = GuessingTendencyStrategy.compute_item_guessing(
                        time_taken_sec=resp.time_taken_seconds,
                        expected_time_sec=resp.expected_time_seconds or 60.0,
                        option_closeness=c_score,
                        is_correct=is_corr,
                        irt_difficulty_b=float(irt_p.get("b", 0.0)),
                        irt_pseudo_guessing_c=float(irt_p.get("c", 0.25)),
                    )

                    scoring_eval = TimeTieredScoringStrategy.calculate_score(
                        is_correct=is_corr,
                        time_taken_sec=resp.time_taken_seconds,
                        expected_time_sec=resp.expected_time_seconds or 60.0,
                        closeness_score=c_score,
                    )
                    resp.final_score = scoring_eval["final_score"]
        except Exception as eval_err:
            logger.debug(f"Real-time evaluation pass skipped: {eval_err}")

        self.session.add(resp)

        # Sync UserQuestionResponse & Log QuestionSwitchLog
        u_resp_res = await self.session.exec(
            select(UserQuestionResponse).where(UserQuestionResponse.exam_response_id == resp.id)
        )
        u_resp = u_resp_res.first()
        if u_resp:
            u_resp.selected_option_id = resp.selected_option_id
            u_resp.initial_selected_option_id = resp.initial_option_id
            u_resp.option_switch_count = resp.option_switch_count
            u_resp.time_taken_seconds = int(resp.time_taken_seconds)
            u_resp.is_flagged_for_review = resp.is_marked_for_review
            self.session.add(u_resp)

        if prev_opt_id != resp.selected_option_id:
            switch_log = QuestionSwitchLog(
                response_id=u_resp.id if u_resp else None,
                exam_response_id=resp.id,
                from_option_id=prev_opt_id,
                to_option_id=resp.selected_option_id,
                timestamp_offset_sec=int(resp.time_taken_seconds),
                created_at=datetime.now(timezone.utc),
            )
            self.session.add(switch_log)
        await self.session.commit()

        summary = await self._compute_response_summary(attempt.id)
        return SaveResponseResponse(
            status="SAVED",
            saved_at=datetime.now(timezone.utc),
            response_summary=summary,
        )

    async def save_responses_batch(
        self,
        attempt_id: int | str,
        user_id: int,
        req: BatchSaveResponseRequest,
    ) -> BatchSaveResponseAck:
        """
        Asynchronously persists a batch of user responses with tracking batch_id and zero data loss.
        """
        attempt = await self._get_attempt_safe(attempt_id, user_id)
        if attempt.status != AttemptStatus.IN_PROGRESS:
            raise HTTPException(
                status_code=403, detail="ATTEMPT_ALREADY_SUBMITTED: Attempt is no longer in progress."
            )

        batch_key = str(req.batch_id)
        BATCH_TRACKER[batch_key] = {
            "batch_id": batch_key,
            "attempt_id": str(attempt_id),
            "status": "ACCEPTED",
            "received_count": len(req.responses),
            "processed_count": 0,
            "error": None,
            "updated_at": datetime.now(timezone.utc),
        }

        logger.info(f"[BATCH:INGEST_START] Ingesting batch '{batch_key}' with {len(req.responses)} responses for attempt {attempt_id}")

        try:
            # Preload all exam responses for this attempt in 1 query
            eq_res = await self.session.exec(
                select(ExamQuestionResponse)
                .where(ExamQuestionResponse.attempt_id == attempt.id)
                .order_by(col(ExamQuestionResponse.created_at).asc(), col(ExamQuestionResponse.id).asc())
            )
            all_resps = eq_res.all()
            resp_by_qid = {r.question_id: r for r in all_resps}

            # Batch preload solutions & exam once (not in loop)
            sol_map: Dict[str, Any] = {}
            sol_num_map: Dict[int, Any] = {}
            try:
                exam_obj = await self.session.get(Exam, attempt.exam_id)
                if exam_obj:
                    sol_doc = await load_exam_solutions_data(exam_obj, self.session, self.storage)
                    sol_list = sol_doc.get("questions", [])
                    sol_map = {str(s.get("question_id")): s for s in sol_list if "question_id" in s}
                    sol_num_map = {int(s["question_number"]): s for s in sol_list if s.get("question_number") is not None}
            except Exception as e_load_err:
                logger.debug(f"Batch sol load skipped: {e_load_err}")

            # Batch preload UserQuestionResponses in 1 single query
            all_resp_ids = [r.id for r in all_resps if r.id]
            u_resp_map: Dict[int, UserQuestionResponse] = {}
            if all_resp_ids:
                u_resp_res = await self.session.exec(
                    select(UserQuestionResponse).where(col(UserQuestionResponse.exam_response_id).in_(all_resp_ids))
                )
                u_resp_map = {u.exam_response_id: u for u in u_resp_res.all() if u.exam_response_id}

            # Batch preload QuestionOption mappings for label-to-id resolution in 1 single query
            all_q_ids = list({r.question_id for r in all_resps if r.question_id})
            for item in req.responses:
                if item.question_id is not None:
                    try:
                        all_q_ids.append(int(item.question_id))
                    except (ValueError, TypeError):
                        pass
            all_q_ids = list(set(all_q_ids))
            opt_label_map: Dict[Tuple[int, str], int] = {}
            if all_q_ids:
                opts_res = await self.session.exec(
                    select(QuestionOption).where(col(QuestionOption.question_id).in_(all_q_ids))
                )
                for opt in opts_res.all():
                    if opt.option_label and opt.id is not None and opt.question_id is not None:
                        opt_label_map[(opt.question_id, opt.option_label.strip().upper())] = opt.id

            switch_logs_to_add: List[QuestionSwitchLog] = []
            # Free plan: answers beyond today's limit are dropped (the exam screen blocks them first)
            quota_loaded = False
            quota: Optional[int] = None
            limit_skipped = 0

            for idx, item in enumerate(req.responses):
                q_id = None
                if item.question_id is not None:
                    try:
                        q_id = int(item.question_id)
                    except (ValueError, TypeError):
                        q_id = None

                resp = resp_by_qid.get(q_id) if q_id is not None else None
                if not resp and idx < len(all_resps):
                    resp = all_resps[idx]

                if not resp:
                    continue

                opt_id = None
                if item.selected_option_id is not None:
                    try:
                        opt_id = int(item.selected_option_id)
                    except (ValueError, TypeError):
                        opt_id = None

                # Fallback to label lookup from preloaded in-memory map
                if opt_id is None and item.selected_option_id is not None and resp.question_id:
                    lbl_str = str(item.selected_option_id).strip().upper()
                    if len(lbl_str) <= 2:
                        opt_id = opt_label_map.get((resp.question_id, lbl_str))

                prev_opt_id = resp.selected_option_id

                is_new_answer = item.selected_option_id is not None and resp.selected_option_id is None and resp.answered_at is None
                if is_new_answer:
                    if not quota_loaded:
                        quota, quota_loaded = await self._answer_quota(user_id), True
                    if quota is not None:
                        if quota <= 0:
                            limit_skipped += 1
                            continue
                        quota -= 1

                if item.selected_option_id is not None:
                    if resp.selected_option_id is None:
                        resp.initial_option_id = opt_id
                        resp.selected_option_id = opt_id
                    elif resp.selected_option_id != opt_id:
                        resp.selected_option_id = opt_id
                        resp.is_switched = True
                        resp.option_switch_count += 1
                else:
                    resp.selected_option_id = None
                if is_new_answer and resp.selected_option_id is not None:
                    resp.answered_at = datetime.now(timezone.utc)

                resp.is_marked_for_review = item.is_marked_for_review
                resp.time_taken_seconds = max(resp.time_taken_seconds, float(item.time_spent_seconds or 0.0))
                resp.confidence_level = (
                    item.confidence_level.value if (item.confidence_level and resp.selected_option_id is not None) else None
                )
                # Round is fixed by the first answer; later option changes keep it
                if resp.selected_option_id is None:
                    resp.answer_round = None
                elif prev_opt_id is None or resp.answer_round is None:
                    resp.answer_round = item.answer_round
                if item.option_switch_count > resp.option_switch_count:
                    resp.option_switch_count = item.option_switch_count

                if resp.selected_option_id is not None:
                    resp.question_status = (
                        QuestionResponseStatus.ANSWERED_AND_MARKED
                        if item.is_marked_for_review
                        else QuestionResponseStatus.ANSWERED
                    )
                else:
                    resp.question_status = (
                        QuestionResponseStatus.MARKED_FOR_REVIEW
                        if item.is_marked_for_review
                        else QuestionResponseStatus.VISITED
                    )

                # Real-time scoring and closeness evaluation in-memory
                if resp.selected_option_id and sol_map:
                    q_sol = sol_map.get(str(resp.question_id))
                    if q_sol:
                        correct_opt_id = q_sol.get("correct_option_id")
                        is_corr = str(resp.selected_option_id) == str(correct_opt_id) if correct_opt_id else False
                        distractors = q_sol.get("distractor_scores", {})
                        user_dist = distractors.get(str(resp.selected_option_id), {})
                        c_score = float(user_dist.get("closeness_score", 1.0 if is_corr else 0.0))

                        resp.is_correct = is_corr
                        resp.closeness_score_awarded = c_score

                        irt_p = q_sol.get("irt_params", {"a": 1.5, "b": 0.0, "c": 0.25})
                        resp.gti_item_score = GuessingTendencyStrategy.compute_item_guessing(
                            time_taken_sec=resp.time_taken_seconds,
                            expected_time_sec=resp.expected_time_seconds or 60.0,
                            option_closeness=c_score,
                            is_correct=is_corr,
                            irt_difficulty_b=float(irt_p.get("b", 0.0)),
                            irt_pseudo_guessing_c=float(irt_p.get("c", 0.25)),
                        )

                        scoring_eval = TimeTieredScoringStrategy.calculate_score(
                            is_correct=is_corr,
                            time_taken_sec=resp.time_taken_seconds,
                            expected_time_sec=resp.expected_time_seconds or 60.0,
                            closeness_score=c_score,
                        )
                        resp.final_score = scoring_eval["final_score"]

                self.session.add(resp)

                u_resp = u_resp_map.get(resp.id)
                if u_resp:
                    u_resp.selected_option_id = resp.selected_option_id
                    u_resp.initial_selected_option_id = resp.initial_option_id
                    u_resp.option_switch_count = resp.option_switch_count
                    u_resp.time_taken_seconds = int(resp.time_taken_seconds)
                    u_resp.is_flagged_for_review = resp.is_marked_for_review
                    self.session.add(u_resp)

                if prev_opt_id != resp.selected_option_id:
                    switch_logs_to_add.append(
                        QuestionSwitchLog(
                            response_id=u_resp.id if u_resp else None,
                            exam_response_id=resp.id,
                            from_option_id=prev_opt_id,
                            to_option_id=resp.selected_option_id,
                            timestamp_offset_sec=int(resp.time_taken_seconds),
                            created_at=item.client_timestamp or datetime.now(timezone.utc),
                        )
                    )

            if switch_logs_to_add:
                self.session.add_all(switch_logs_to_add)

            await self.session.flush()
            await self.session.commit()

            BATCH_TRACKER[batch_key]["status"] = "PROCESSED"
            BATCH_TRACKER[batch_key]["processed_count"] = len(req.responses)
            BATCH_TRACKER[batch_key]["updated_at"] = datetime.now(timezone.utc)

            # Instant in-memory summary calculation without extra DB queries
            ans_count = sum(1 for r in all_resps if r.selected_option_id is not None)
            mrk_count = sum(1 for r in all_resps if r.is_marked_for_review)
            tot_count = len(all_resps) or attempt.total_questions
            unatt_count = max(0, tot_count - ans_count)

            summary = ResponseSummary(
                answered_count=ans_count,
                marked_for_review_count=mrk_count,
                unattempted_count=unatt_count,
                total=tot_count,
            )
            logger.info(f"[BATCH:INGEST_SUCCESS] Successfully persisted batch '{batch_key}' ({len(req.responses)} items). Answered={summary.answered_count}, Marked={summary.marked_for_review_count}")

            return BatchSaveResponseAck(
                batch_id=batch_key,
                status="PROCESSED",
                received_count=len(req.responses),
                response_summary=summary,
                daily_limit_skipped=limit_skipped,
            )
        except Exception as e:
            logger.error(f"[BATCH:INGEST_ERROR] Failed to persist batch '{batch_key}': {e}", exc_info=True)
            BATCH_TRACKER[batch_key]["status"] = "FAILED"
            BATCH_TRACKER[batch_key]["error"] = str(e)
            BATCH_TRACKER[batch_key]["updated_at"] = datetime.now(timezone.utc)
            raise HTTPException(
                status_code=500, detail=f"BATCH_PROCESSING_FAILED: {str(e)}"
            )

    def get_batch_status(self, batch_id: str) -> BatchStatusResponse:
        logger.info(f"[BATCH:STATUS_CHECK] Checking status for batch '{batch_id}'")
        info = BATCH_TRACKER.get(str(batch_id))
        if not info:
            return BatchStatusResponse(
                batch_id=str(batch_id),
                status="PROCESSED",
                processed_count=0,
                error=None,
                updated_at=datetime.now(timezone.utc),
            )
        return BatchStatusResponse(
            batch_id=info["batch_id"],
            status=info["status"],
            processed_count=info.get("processed_count", 0),
            error=info.get("error"),
            updated_at=info.get("updated_at", datetime.now(timezone.utc)),
        )


    async def reveal_answer(
        self, attempt_id: int | str, user_id: int, question_id: int | str
    ) -> RevealAnswerResponse:
        attempt = await self._get_attempt_safe(attempt_id, user_id)
        if attempt.status != AttemptStatus.IN_PROGRESS:
            raise HTTPException(
                status_code=403, detail="ATTEMPT_ALREADY_SUBMITTED: Attempt is no longer in progress."
            )

        if attempt.mode == AttemptMode.EXAM:
            raise HTTPException(
                status_code=403,
                detail="REVEAL_BLOCKED_IN_EXAM_MODE: Answer reveal is blocked in real EXAM simulation mode.",
            )

        q_id = None
        if question_id is not None:
            try:
                q_id = int(question_id)
            except (ValueError, TypeError):
                q_id = None

        resp = None
        if q_id is not None:
            r_stmt = select(ExamQuestionResponse).where(
                ExamQuestionResponse.attempt_id == attempt.id,
                ExamQuestionResponse.question_id == q_id,
            )
            r_res = await self.session.exec(r_stmt)
            resp = r_res.first()

        if not resp:
            all_res = await self.session.exec(
                select(ExamQuestionResponse)
                .where(ExamQuestionResponse.attempt_id == attempt.id)
                .order_by(col(ExamQuestionResponse.created_at).asc(), col(ExamQuestionResponse.id).asc())
            )
            all_resps = all_res.all()
            if 1 <= attempt.current_question_index <= len(all_resps):
                resp = all_resps[attempt.current_question_index - 1]
            elif all_resps:
                resp = all_resps[0]
            if resp:
                q_id = resp.question_id

        if not resp or resp.selected_option_id is None:
            raise HTTPException(
                status_code=422,
                detail="NO_OPTION_SELECTED: You must select an option before revealing the answer.",
            )

        exam = await self.session.get(Exam, attempt.exam_id)
        if not exam:
            raise HTTPException(status_code=404, detail="EXAM_NOT_FOUND: Associated exam not found.")

        q_model = await self.session.get(Question, resp.question_id) if resp.question_id else None
        q_num = q_model.question_number_in_paper if q_model else attempt.current_question_index

        # --- S3 Solutions Storage Commented Out (Using Direct PostgreSQL DB) ---
        # paper_set = exam.paper_set_code or "SET_A"
        # clean_set = str(paper_set).strip().lower().replace("_", "-")
        # s_folder = exam.solutions_json_folder_path or f"artifacts/{exam.code}/{clean_set}/json/solutions"
        # s_filename = f"Q{q_num:03d}.json"
        # s3_indiv_sol_path = f"{s_folder.rstrip('/')}/{s_filename}"
        # s_json_path = exam.solutions_json_path or f"exams/{exam.code}/exam_solutions.json"
        #
        # q_sol = None
        # try:
        #     if await self.storage.exists(s3_indiv_sol_path):
        #         q_sol = await self.storage.download_json(s3_indiv_sol_path)
        # except Exception:
        #     q_sol = None
        #
        # if not q_sol:
        #     try:
        #         if await self.storage.exists(s_json_path):
        #             solutions_doc = await self.storage.download_json(s_json_path)
        #             sol_list = solutions_doc.get("questions", [])
        #             q_sol = next((s for s in sol_list if str(s.get("question_id")) == str(resp.question_id)), None)
        #             if not q_sol and q_num:
        #                 q_sol = next((s for s in sol_list if s.get("question_number") == q_num), None)
        #     except Exception:
        #         q_sol = None

        q_sol = None

        # 2. Database Query for Solution & Distractor Analysis
        if not q_sol:
            if not q_model:
                raise HTTPException(status_code=404, detail="Question not found in S3 or database.")
            opts_res = await self.session.exec(
                select(QuestionOption)
                .where(QuestionOption.question_id == q_model.id)
                .order_by(col(QuestionOption.display_order).asc())
            )
            db_opts = opts_res.all()
            correct_opt = next((o for o in db_opts if o.is_correct), None)
            if not correct_opt:
                raise HTTPException(status_code=404, detail="Correct option not configured for this question.")

            opt_ids = [o.id for o in db_opts]
            # Explanations and option analysis in the attempt's language, else English, else any
            attempt_lang = parse_language(attempt.language or "en")

            def _lang_rank(lang) -> int:
                return 0 if lang == attempt_lang else (1 if lang == LanguageCode.ENGLISH else 2)

            trans_by_opt = {}
            qr_by_opt = {}
            if opt_ids:
                t_stmt = select(OptionTranslation).where(OptionTranslation.option_id.in_(opt_ids))
                t_res = (await self.session.exec(t_stmt)).all()
                # Per option: a row that has an analysis, in the best language available
                for t in sorted(t_res, key=lambda t: (not t.distractor_analysis, _lang_rank(t.language))):
                    trans_by_opt.setdefault(t.option_id, t)

                qr_stmt = select(QuestionOptionReasoning).where(QuestionOptionReasoning.question_option_id.in_(opt_ids))
                qr_res = (await self.session.exec(qr_stmt)).all()
                qr_by_opt = {qr.question_option_id: qr for qr in qr_res}

            expl_rows = (await self.session.exec(
                select(QuestionExplanation).where(QuestionExplanation.question_id == q_model.id)
            )).all()
            db_expl = min(expl_rows, key=lambda e: (_lang_rank(e.language), e.id or 0), default=None)
            detailed_sol = (
                db_expl.detailed_solution
                if (db_expl and db_expl.detailed_solution)
                else f"**Option ({correct_opt.option_label}) is correct.**\n\nStandard constitutional and syllabus reasoning."
            )
            core_concept = db_expl.core_concept if (db_expl and db_expl.core_concept) else "Core conceptual analysis"
            common_traps = (
                db_expl.common_traps_json
                if (db_expl and db_expl.common_traps_json)
                else ([db_expl.common_mistake] if (db_expl and db_expl.common_mistake) else [])
            )
            key_takeaways = db_expl.key_takeaways_json if (db_expl and db_expl.key_takeaways_json) else []

            expl_dict = {
                "detailed_solution": detailed_sol,
                "detailed_text": detailed_sol,
                "text": detailed_sol,
                "core_concept": core_concept,
                "common_traps": common_traps,
                "traps": common_traps,
                "key_takeaways": key_takeaways,
                "key_takeaway": key_takeaways[0] if key_takeaways else (db_expl.common_mistake or ""),
            }

            # Collect full reverse logic source across explanation and options if present
            full_rl_source = (db_expl.reverse_logic or "").strip() if db_expl else ""
            if not full_rl_source and detailed_sol and ("Reverse Logic" in detailed_sol or "Why the other options" in detailed_sol):
                full_rl_source = detailed_sol
            if not full_rl_source:
                for o in db_opts:
                    t = trans_by_opt.get(o.id)
                    if t and t.distractor_analysis and ("Reverse Logic" in t.distractor_analysis or "Why the other options" in t.distractor_analysis or "Option (B)" in t.distractor_analysis or "रिवर्स लॉजिक" in t.distractor_analysis):
                        full_rl_source = t.distractor_analysis
                        break

            distractor_map = {}
            for o in db_opts:
                t = trans_by_opt.get(o.id)
                qr = qr_by_opt.get(o.id)
                da = None
                if t and t.distractor_analysis:
                    da = t.distractor_analysis
                elif qr:
                    why_t = (qr.why_tempting or "").strip()
                    whats_t = (qr.whats_actually_true or "").strip()
                    if why_t and whats_t:
                        da = f"Why it seems tempting — {why_t}\n\nWhat's actually true — {whats_t}"
                    elif whats_t:
                        da = whats_t
                    elif why_t:
                        da = why_t

                if not da and not o.is_correct and full_rl_source:
                    da = extract_option_analysis_from_text(full_rl_source, o.option_label)

                if o.is_correct and da:
                    da = clean_correct_option_text(da)

                c_score = o.closeness_score if o.closeness_score is not None else (1.0 if o.is_correct else 0.0)
                opt_text = t.option_text if t else f"Option {o.option_label}"

                distractor_map[str(o.id)] = {
                    "option_id": str(o.id),
                    "label": o.option_label,
                    "text": opt_text,
                    "closeness_score": c_score,
                    "is_correct": o.is_correct,
                    "classification": ClosenessEvaluator.classify_option(c_score),
                    "distractor_analysis": da or "",
                    "analysis": da or "",
                }

            q_sol = {
                "question_id": str(q_model.id),
                "question_number": q_model.question_number_in_paper,
                "correct_option_id": str(correct_opt.id),
                "correct_option_label": correct_opt.option_label,
                "distractor_scores": distractor_map,
                "explanation": expl_dict,
            }

        if not q_sol:
            raise HTTPException(status_code=404, detail="Solution record not found for this question.")

        correct_opt_id = str(q_sol["correct_option_id"])
        user_opt_id = str(resp.selected_option_id)
        is_corr = user_opt_id == correct_opt_id

        distractors = q_sol.get("distractor_scores", {})
        user_dist = distractors.get(user_opt_id, {})
        c_score = float(user_dist.get("closeness_score", 1.0 if is_corr else 0.0))
        c_class = ClosenessEvaluator.classify_option(c_score)

        user_label = user_dist.get("label", "A")

        # Update DB response record immediately
        resp.answer_revealed = True
        resp.is_correct = is_corr
        resp.closeness_score_awarded = c_score

        scoring_eval = TimeTieredScoringStrategy.calculate_score(
            is_correct=is_corr,
            time_taken_sec=resp.time_taken_seconds,
            expected_time_sec=resp.expected_time_seconds,
            closeness_score=c_score,
        )
        resp.final_score = scoring_eval["final_score"]

        self.session.add(resp)
        await self.session.commit()

        return RevealAnswerResponse(
            question_id=str(question_id),
            question_number=q_sol.get("question_number", 1),
            correct_option_id=correct_opt_id,
            correct_option_label=q_sol.get("correct_option_label", "A"),
            is_user_correct=is_corr,
            user_selected_option_id=user_opt_id,
            user_selected_label=user_label,
            marks_awarded=resp.final_score,
            closeness_score=c_score,
            closeness_classification=c_class,
            explanation=q_sol.get("explanation", {}),
            distractor_scores=distractors,
        )

    async def heartbeat(
        self, attempt_id: int | str, user_id: int, req: HeartbeatRequest
    ) -> HeartbeatResponse:
        attempt = await self._get_attempt_safe(attempt_id, user_id)
        if attempt.status != AttemptStatus.IN_PROGRESS:
            raise HTTPException(
                status_code=403, detail="ATTEMPT_ALREADY_SUBMITTED: Attempt is no longer in progress."
            )

        now_dt = datetime.now(timezone.utc)
        start_dt = attempt.started_at.replace(tzinfo=timezone.utc) if attempt.started_at.tzinfo is None else attempt.started_at
        elapsed = (now_dt - start_dt).total_seconds()

        server_remaining = max(0, attempt.max_duration_seconds - int(elapsed))
        final_remaining = min(req.remaining_time_seconds, server_remaining)

        attempt.time_spent_seconds = elapsed
        # Remember where the student is so a resume reopens that question
        if req.active_question_id is not None:
            try:
                active_qid = int(req.active_question_id)
            except (ValueError, TypeError):
                active_qid = None
            if active_qid is not None:
                qid_res = await self.session.exec(
                    select(ExamQuestionResponse.question_id)
                    .where(ExamQuestionResponse.attempt_id == attempt.id)
                    .order_by(col(ExamQuestionResponse.created_at).asc(), col(ExamQuestionResponse.id).asc())
                )
                ordered_qids = list(qid_res.all())
                if active_qid in ordered_qids:
                    attempt.current_question_index = ordered_qids.index(active_qid) + 1
        self.session.add(attempt)
        await self.session.commit()

        # Check for auto-submit
        if final_remaining <= 0:
            submit_res = await self.submit_exam(
                attempt_id=attempt.id,
                user_id=user_id,
                req=SubmitExamRequest(submission_reason="TIMER_EXPIRED"),
            )
            return HeartbeatResponse(
                server_time=now_dt,
                remaining_time_seconds=0,
                status=AttemptStatus.SUBMITTED,
                auto_submitted=True,
                submission_summary=submit_res,
            )

        return HeartbeatResponse(
            server_time=now_dt,
            remaining_time_seconds=final_remaining,
            status=attempt.status,
            auto_submitted=False,
        )

    async def _select_dynamic_questions(self, req: StartExamRequest) -> List[Tuple[int, int, Any]]:
        """Random published questions matching the subject-wise filters, as (question_id, number, expected_time)."""
        q_stmt = await self._dynamic_questions_query(req)
        if q_stmt is None:
            return []
        limit = req.dynamic_limit if req.dynamic_limit and req.dynamic_limit > 0 else 100
        q_stmt = q_stmt.order_by(func.random()).limit(limit)
        rows = (await self.session.exec(q_stmt)).all()
        return [(r.id, i, r.expected_time_seconds) for i, r in enumerate(rows, 1)]

    async def count_dynamic_questions(self, req: StartExamRequest) -> int:
        """How many published questions the subject-wise filters match: the pool a test draws from."""
        q_stmt = await self._dynamic_questions_query(req)
        if q_stmt is None:
            return 0
        return (await self.session.exec(select(func.count()).select_from(q_stmt.subquery()))).one()

    async def _dynamic_questions_query(self, req: StartExamRequest):
        """Published questions matching the subject-wise filters, or None when the chosen exams have no papers."""
        from sqlalchemy import or_

        # Each level takes one name or several (';;'-joined); a question matches any of them
        subject = [n.lower() for n in _names_filter(req.dynamic_subject)]
        topic = [n.lower() for n in _names_filter(req.dynamic_topic)]
        subtopic = [n.lower() for n in _names_filter(req.dynamic_subtopic)]

        q_stmt = (
            select(Question.id, Question.expected_time_seconds)
            .join(Exam, Exam.id == Question.exam_id, isouter=True)
            .where(Question.status == QuestionStatus.PUBLISHED)
        )

        if subject or topic or subtopic:
            # A question is tagged through question_hierarchy_links and/or its own subtopic_id; accept either.
            link_stmt = (
                select(QuestionHierarchyLink.question_id)
                .join(Subtopic, Subtopic.id == QuestionHierarchyLink.subtopic_id)
                .join(Topic, Topic.id == Subtopic.topic_id)
                .join(Subject, Subject.id == Topic.subject_id)
            )
            own_stmt = (
                select(Question.id)
                .join(Subtopic, Subtopic.id == Question.subtopic_id)
                .join(Topic, Topic.id == Subtopic.topic_id)
                .join(Subject, Subject.id == Topic.subject_id)
            )
            for col_, values in ((Subject.name, subject), (Topic.name, topic), (Subtopic.name, subtopic)):
                if values:
                    link_stmt = link_stmt.where(func.lower(col_).in_(values))
                    own_stmt = own_stmt.where(func.lower(col_).in_(values))
            q_stmt = q_stmt.where(or_(Question.id.in_(link_stmt), Question.id.in_(own_stmt)))

        years = [int(y) for y in _csv_filter(req.dynamic_years) if y.isdigit()]
        if years:
            q_stmt = q_stmt.where(func.coalesce(Question.source_year, Exam.source_year).in_(years))

        levels = [DifficultyLevel(v.upper()) for v in _csv_filter(getattr(req, "dynamic_difficulty", None))]
        if levels:
            q_stmt = q_stmt.where(col(Question.difficulty).in_(levels))

        paper_sets = [v.upper() for v in _csv_filter(getattr(req, "dynamic_sets", None))]
        if paper_sets:
            # A mixed bank's set is a placeholder (its questions come from many papers), so it never matches
            q_stmt = q_stmt.where(func.upper(Exam.paper_set_code).in_(paper_sets), col(Exam.is_mixed_bank).is_not(True))

        type_codes = await load_exam_type_codes(self.session)
        exam_names = {canonical_exam_name(e, type_codes).upper() for e in _csv_filter(req.dynamic_exams)}
        if exam_names:
            exam_rows = (await self.session.exec(select(Exam.id, Exam.name, Exam.code))).all()
            exam_ids = [
                r.id for r in exam_rows
                if not str(r.code or "").startswith("DYN_")
                and canonical_exam_name(r.name or r.code, type_codes) in exam_names
            ]
            if not exam_ids:
                return None
            q_stmt = q_stmt.where(Question.exam_id.in_(exam_ids))
        return q_stmt

    async def get_exam_status(
        self, attempt_id: int | str, user_id: int
    ) -> ExamStatusResponse:
        attempt = await self._get_attempt_safe(attempt_id, user_id)
        exam = await self.session.get(Exam, attempt.exam_id)
        if not exam:
            raise HTTPException(status_code=404, detail="EXAM_NOT_FOUND: Associated exam not found.")

        now_dt = datetime.now(timezone.utc)
        start_dt = attempt.started_at.replace(tzinfo=timezone.utc) if attempt.started_at.tzinfo is None else attempt.started_at
        elapsed = (now_dt - start_dt).total_seconds()
        remaining = max(0, attempt.max_duration_seconds - int(elapsed)) if attempt.status == AttemptStatus.IN_PROGRESS else 0

        # Fetch responses & palette
        resp_res = await self.session.exec(
            select(ExamQuestionResponse)
            .where(ExamQuestionResponse.attempt_id == attempt.id)
            .order_by(col(ExamQuestionResponse.created_at).asc())
        )
        responses = resp_res.all()

        palette = []
        for index, r in enumerate(responses, 1):
            palette.append(
                QuestionPaletteItem(
                    question_number=index,
                    question_id=str(r.question_id),
                    question_status=r.question_status,
                )
            )

        summary = await self._compute_response_summary(attempt.id)

        return ExamStatusResponse(
            attempt_id=str(attempt.id),
            exam_id=str(exam.id),
            exam_name=exam.name,
            status=attempt.status,
            mode=attempt.mode,
            started_at=attempt.started_at,
            max_duration_seconds=attempt.max_duration_seconds,
            remaining_seconds=remaining,
            current_question_index=attempt.current_question_index,
            total_questions=attempt.total_questions,
            response_summary=summary,
            palette=palette,
            questions_presigned_url=None,
            questions_folder_url=None,
            language=attempt.language or "en",
        )

    async def submit_exam(
        self,
        attempt_id: int | str,
        user_id: int,
        req: SubmitExamRequest,
        background_tasks: Optional[BackgroundTasks] = None,
    ) -> SubmitExamResponse:
        attempt = await self._get_attempt_safe(attempt_id, user_id)

        # Parameter 7: Idempotency Check
        if attempt.status in (AttemptStatus.SUBMITTED, AttemptStatus.EVALUATED):
            acc_pct = round((attempt.total_correct / max(1, attempt.total_questions)) * 100.0, 1)
            eval_stat = "COMPLETED" if attempt.status == AttemptStatus.EVALUATED else "PROCESSING"
            return SubmitExamResponse(
                attempt_id=str(attempt.id),
                status=attempt.status,
                submitted_at=attempt.submitted_at or datetime.now(timezone.utc),
                submission_reason=attempt.submission_reason or "USER_CLICKED_SUBMIT",
                raw_score=attempt.total_score,
                max_score=attempt.max_possible_score,
                accuracy_percentage=acc_pct,
                correct_count=attempt.total_correct,
                incorrect_count=attempt.total_incorrect,
                unattempted_count=attempt.total_unattempted,
                time_taken_seconds=attempt.time_spent_seconds,
                max_duration_seconds=attempt.max_duration_seconds,
                evaluation_status=eval_stat,
                evaluation_message="Attempt has already been submitted and processed.",
            )

        exam = await self.session.get(Exam, attempt.exam_id)
        if not exam:
            raise HTTPException(status_code=404, detail="EXAM_NOT_FOUND: Associated exam not found.")

        now_dt = datetime.now(timezone.utc)
        start_dt = attempt.started_at.replace(tzinfo=timezone.utc) if attempt.started_at.tzinfo is None else attempt.started_at
        total_time_spent = (now_dt - start_dt).total_seconds()
        server_remaining = attempt.max_duration_seconds - int(total_time_spent)

        # Parameter 12: Validate submission_reason server-side
        final_reason = req.submission_reason
        if final_reason == "TIMER_EXPIRED" and server_remaining > 10:
            final_reason = "USER_CLICKED_SUBMIT"

        from app.engine.post_submission_pipeline import load_exam_solutions_data

        # 1. Batch preload all existing responses for this attempt in 1 query
        resp_res = await self.session.exec(
            select(ExamQuestionResponse).where(ExamQuestionResponse.attempt_id == attempt.id)
        )
        responses = list(resp_res.all())
        resp_by_qid: Dict[int, ExamQuestionResponse] = {r.question_id: r for r in responses if r.question_id}

        # 2. Ingest final batch responses if provided in submit payload
        if req.responses and len(req.responses) > 0:
            # Pre-collect question IDs needing QuestionOption label resolution
            q_ids_needing_options = []
            for item in req.responses:
                q_id = int(item.question_id) if item.question_id and str(item.question_id).isdigit() else None
                if not q_id:
                    continue
                opt_raw = item.selected_option_id
                if opt_raw is not None and not (isinstance(opt_raw, int) or str(opt_raw).isdigit()):
                    q_ids_needing_options.append(q_id)

            submit_opt_label_map: Dict[Tuple[int, str], int] = {}
            if q_ids_needing_options:
                opt_res = await self.session.exec(
                    select(QuestionOption).where(col(QuestionOption.question_id).in_(list(set(q_ids_needing_options))))
                )
                for opt in opt_res.all():
                    if opt.option_label and opt.id is not None and opt.question_id is not None:
                        submit_opt_label_map[(opt.question_id, opt.option_label.strip().upper())] = opt.id

            submit_quota_loaded = False
            submit_quota: Optional[int] = None
            for item in req.responses:
                try:
                    q_id = int(item.question_id) if item.question_id and str(item.question_id).isdigit() else None
                    if not q_id:
                        continue
                    opt_id = int(item.selected_option_id) if item.selected_option_id and str(item.selected_option_id).isdigit() else None
                    if opt_id is None and item.selected_option_id is not None:
                        lbl_str = str(item.selected_option_id).strip().upper()
                        if len(lbl_str) <= 2:
                            opt_id = submit_opt_label_map.get((q_id, lbl_str))

                    resp = resp_by_qid.get(q_id)
                    if not resp:
                        resp = ExamQuestionResponse(
                            attempt_id=attempt.id,
                            question_id=q_id,
                            question_status=QuestionResponseStatus.VISITED if opt_id else QuestionResponseStatus.UNVISITED,
                            expected_time_seconds=60.0,
                        )
                        responses.append(resp)
                        resp_by_qid[q_id] = resp
                    if opt_id and resp.selected_option_id is None and resp.answered_at is None:
                        # A new answer at submit time still counts toward the free test questions
                        if not submit_quota_loaded:
                            submit_quota, submit_quota_loaded = await self._answer_quota(user_id), True
                        if submit_quota is not None:
                            if submit_quota <= 0:
                                opt_id = None
                            else:
                                submit_quota -= 1
                        if opt_id:
                            resp.answered_at = datetime.now(timezone.utc)
                    if opt_id:
                        resp.selected_option_id = opt_id
                        resp.question_status = QuestionResponseStatus.ANSWERED_AND_MARKED if item.is_marked_for_review else QuestionResponseStatus.ANSWERED
                        if item.confidence_level:
                            resp.confidence_level = item.confidence_level.value
                        if item.answer_round and resp.answer_round is None:
                            resp.answer_round = item.answer_round
                    resp.is_marked_for_review = item.is_marked_for_review
                    resp.time_taken_seconds = max(resp.time_taken_seconds, float(item.time_spent_seconds or 0.0))
                    if getattr(item, "is_switched", False):
                        resp.is_switched = True
                    if getattr(item, "option_switch_count", 0) > resp.option_switch_count:
                        resp.option_switch_count = item.option_switch_count
                        resp.is_switched = True
                    self.session.add(resp)
                except Exception as resp_err:
                    logger.warning(f"Error persisting submit response item: {resp_err}")

        # 3. Load solutions doc & question paper number mapping once
        solutions_doc = await load_exam_solutions_data(exam, self.session, self.storage)
        sol_list = solutions_doc.get("questions", [])
        sol_map = {str(s.get("question_id")): s for s in sol_list if "question_id" in s}
        sol_num_map = {int(s["question_number"]): s for s in sol_list if s.get("question_number") is not None}

        # 4. If responses is empty, auto-seed from exam questions in DB or solutions_doc
        if not responses:
            seeded_resps = []
            q_res = await self.session.exec(
                select(Question).where(Question.exam_id == exam.id).order_by(col(Question.question_number_in_paper))
            )
            q_rows = q_res.all()
            if q_rows:
                for index, q_obj in enumerate(q_rows, 1):
                    seeded_resps.append(
                        ExamQuestionResponse(
                            attempt_id=attempt.id,
                            question_id=q_obj.id,
                            question_status=QuestionResponseStatus.UNVISITED,
                            expected_time_seconds=float(q_obj.expected_time_seconds or 60.0),
                            time_taken_seconds=0.0,
                            is_correct=False,
                            final_score=0.0,
                        )
                    )
            elif sol_list:
                for index, s_item in enumerate(sol_list, 1):
                    if s_item.get("question_id") and str(s_item["question_id"]).isdigit():
                        try:
                            qid = int(s_item["question_id"])
                        except (ValueError, TypeError):
                            continue
                        seeded_resps.append(
                            ExamQuestionResponse(
                                attempt_id=attempt.id,
                                question_id=qid,
                                question_status=QuestionResponseStatus.UNVISITED,
                                expected_time_seconds=float(s_item.get("expected_time_seconds") or 60.0),
                                time_taken_seconds=0.0,
                                is_correct=False,
                                final_score=0.0,
                            )
                        )
            if seeded_resps:
                self.session.add_all(seeded_resps)
                responses = seeded_resps

        # Batch preload question numbers for all response questions to avoid N+1 DB queries in scoring loop
        all_scoring_q_ids = list({r.question_id for r in responses if r.question_id})
        q_paper_nums: Dict[int, int] = {}
        # Each question's own marking scheme (set from the exam type at import), not UPSC for every paper
        q_marks: Dict[int, Tuple[float, float]] = {}
        if all_scoring_q_ids:
            q_meta_res = await self.session.exec(
                select(Question.id, Question.question_number_in_paper, Question.marks, Question.negative_marks)
                .where(col(Question.id).in_(all_scoring_q_ids))
            )
            for q_id, q_num, q_pos, q_neg in q_meta_res.all():
                if q_num is not None:
                    q_paper_nums[q_id] = q_num
                q_marks[q_id] = question_marks(q_pos, q_neg)

        tot_correct = 0
        tot_incorrect = 0
        tot_unattempted = 0
        tot_raw_score = 0.0
        # The most this attempt's questions can score; the exam's stored total when they aren't known
        max_possible = (
            round(sum(q_marks.get(r.question_id, (UPSC_MARKS, 0.0))[0] for r in responses), 2)
            if q_marks else float(exam.total_marks or 200.0)
        )

        for r in responses:
            if r.selected_option_id is None:
                tot_unattempted += 1
                r.is_correct = False
                r.final_score = 0.0
            else:
                q_sol = sol_map.get(str(r.question_id), {})
                if not q_sol and r.question_id in q_paper_nums:
                    paper_num = q_paper_nums[r.question_id]
                    q_sol = sol_num_map.get(paper_num, {})

                correct_opt_id = q_sol.get("correct_option_id")
                is_corr = (str(r.selected_option_id) == str(correct_opt_id)) if correct_opt_id else False

                distractors = q_sol.get("distractor_scores", {})
                user_dist = distractors.get(str(r.selected_option_id), {})
                c_score = float(user_dist.get("closeness_score", 1.0 if is_corr else 0.0))

                r.is_correct = is_corr
                r.closeness_score_awarded = c_score

                pos, neg = q_marks.get(r.question_id, (UPSC_MARKS, UPSC_NEGATIVE))
                r.final_score = round(awarded(is_corr, True, pos, neg), 4)

                if is_corr:
                    tot_correct += 1
                else:
                    tot_incorrect += 1

                tot_raw_score += r.final_score

            self.session.add(r)

        attempt.status = AttemptStatus.SUBMITTED
        attempt.submitted_at = now_dt
        attempt.submission_reason = final_reason
        attempt.total_correct = tot_correct
        attempt.total_incorrect = tot_incorrect
        attempt.total_unattempted = tot_unattempted
        attempt.total_questions_attempted = tot_correct + tot_incorrect
        attempt.total_score = round(tot_raw_score, 2)
        attempt.max_possible_score = max_possible

        # Accurate telemetry time computation: sum of per-question elapsed times without compiler overhead
        sum_question_time = sum(float(r.time_taken_seconds or 0.0) for r in responses)
        if sum_question_time > 0:
            final_time_spent = min(float(attempt.max_duration_seconds), sum_question_time)
        else:
            final_time_spent = min(float(attempt.max_duration_seconds), total_time_spent)
        attempt.time_spent_seconds = round(final_time_spent, 1)

        self.session.add(attempt)

        # Sync UserTestAttempt
        u_att_res = await self.session.exec(
            select(UserTestAttempt).where(UserTestAttempt.exam_attempt_id == attempt.id)
        )
        u_att = u_att_res.first()
        if u_att:
            u_att.status = attempt.status
            u_att.score_raw = attempt.total_score
            u_att.total_time_spent_sec = int(attempt.time_spent_seconds)
            u_att.submitted_at = now_dt
            self.session.add(u_att)

        await self.session.flush()
        await self.session.commit()

        from app.cache import invalidate_attempt_cache
        await invalidate_attempt_cache(attempt.id, str(user_id))

        # Enqueue async post-submission pipeline
        from app.engine.post_submission_pipeline import run_post_submission_pipeline
        if attempt.id:
            if background_tasks:
                background_tasks.add_task(run_post_submission_pipeline, attempt.id)
            else:
                asyncio.create_task(run_post_submission_pipeline(attempt.id))

        acc_pct = round((tot_correct / max(1, attempt.total_questions)) * 100.0, 1)

        return SubmitExamResponse(
            attempt_id=str(attempt.id),
            status=attempt.status,
            submitted_at=now_dt,
            submission_reason=final_reason,
            raw_score=attempt.total_score,
            max_score=max_possible,
            accuracy_percentage=acc_pct,
            correct_count=tot_correct,
            incorrect_count=tot_incorrect,
            unattempted_count=tot_unattempted,
            time_taken_seconds=attempt.time_spent_seconds,
            max_duration_seconds=attempt.max_duration_seconds,
            evaluation_status="PROCESSING",
            evaluation_message="Psychometric analysis is being computed in the background. Full report will be available shortly.",
        )

    async def list_user_attempts(
        self,
        user_id: int,
        skip: int = 0,
        limit: int = 20,
        exam_id: Optional[int] = None,
        status_filter: Optional[str | AttemptStatus] = None,
        subject_wise: bool = False,
    ) -> Dict[str, Any]:
        """Parameter 13: List candidate's exam attempts history, newest first."""
        from app.cache import get_cache, build_cache_key
        cache = get_cache()
        status_str = str(status_filter.value if hasattr(status_filter, "value") else status_filter) if status_filter else None
        cache_key = build_cache_key(
            "attempts:user",
            str(user_id),
            skip=skip,
            limit=limit,
            exam_id=str(exam_id) if exam_id else None,
            status=status_str,
            subject_wise=subject_wise or None,
        )
        cached_data = await cache.get(cache_key)
        if cached_data is not None:
            return cached_data

        filters = [ExamAttempt.user_id == user_id]
        if exam_id:
            filters.append(ExamAttempt.exam_id == exam_id)
        if subject_wise:
            filters.append(col(ExamAttempt.exam_id).in_(select(Exam.id).where(col(Exam.code).startswith("DYN_"))))
        if status_filter:
            if isinstance(status_filter, str) and "," in status_filter:
                raw_parts = [s.strip().upper() for s in status_filter.split(",") if s.strip()]
                matched_statuses = []
                for p in raw_parts:
                    if hasattr(AttemptStatus, p):
                        matched_statuses.append(AttemptStatus[p])
                    elif p == "COMPLETED":
                        matched_statuses.extend([AttemptStatus.SUBMITTED, AttemptStatus.EVALUATED])
                if matched_statuses:
                    filters.append(col(ExamAttempt.status).in_(list(set(matched_statuses))))
            elif isinstance(status_filter, str) and hasattr(AttemptStatus, status_filter.upper()):
                filters.append(ExamAttempt.status == AttemptStatus[status_filter.upper()])
            elif isinstance(status_filter, AttemptStatus):
                filters.append(ExamAttempt.status == status_filter)

        from sqlmodel import func
        count_stmt = select(func.count()).select_from(ExamAttempt).where(*filters)
        total_res = await self.session.exec(count_stmt)
        total_count = total_res.first() or 0

        # report_metadata_json can be hundreds of KB (occasionally >1MB) per
        # attempt, but only a handful of small keys are needed here. Extract
        # just those server-side instead of pulling the full ORM entity (and
        # the whole blob) over the wire for every row in the page.
        meta_col = ExamAttempt.report_metadata_json
        list_stmt = (
            select(
                ExamAttempt.id,
                ExamAttempt.exam_id,
                ExamAttempt.mode,
                ExamAttempt.status,
                ExamAttempt.total_score,
                ExamAttempt.max_possible_score,
                ExamAttempt.total_questions,
                ExamAttempt.total_questions_attempted,
                ExamAttempt.max_duration_seconds,
                ExamAttempt.started_at,
                ExamAttempt.submitted_at,
                meta_col.op("->>")("is_guest_synced").label("is_guest_synced"),
                meta_col.op("->>")("guest_session_id").label("guest_session_id"),
                meta_col.op("->>")("topic_name").label("topic_name"),
                meta_col.op("->>")("subtopic_name").label("subtopic_name"),
                meta_col.op("->>")("traceable_exam_name").label("traceable_exam_name"),
                meta_col.op("->")("metadata").op("->")("exam_attempt").op("->>")("exam_name").label("meta_exam_name"),
                # The title the post-submission report saved (e.g. 'Guest Practice: Biology (6 Questions)')
                meta_col.op("->>")("exam_name").label("report_exam_name"),
            )
            .where(*filters)
            .order_by(col(ExamAttempt.created_at).desc(), col(ExamAttempt.id).desc())
            .offset(skip)
            .limit(limit)
        )

        res = await self.session.exec(list_stmt)
        attempts = res.all()

        exam_ids = {att.exam_id for att in attempts if att.exam_id is not None}
        exam_names_by_id: Dict[int, str] = {}
        exam_codes_by_id: Dict[int, str] = {}
        if exam_ids:
            exams_res = await self.session.exec(select(Exam.id, Exam.name, Exam.code).where(col(Exam.id).in_(exam_ids)))
            for e_id, e_name, e_code in exams_res.all():
                exam_names_by_id[e_id] = e_name
                exam_codes_by_id[e_id] = e_code

        items = []
        for att in attempts:
            is_guest = bool((att.is_guest_synced or "").lower() == "true" or att.guest_session_id)
            is_practice = (att.mode == AttemptMode.PRACTICE) or is_guest or bool(att.topic_name)

            topic_desc = att.subtopic_name or att.topic_name
            q_cnt = att.total_questions or (att.total_questions_attempted or 0)
            if is_guest:
                name_str = f"Guest Practice: {topic_desc or 'Topic Practice'} ({q_cnt} Qs)"
            elif is_practice:
                name_str = f"Practice Test: {topic_desc or 'Topic Practice'} ({q_cnt} Qs)"
            else:
                name_str = exam_names_by_id.get(att.exam_id) or "Full Paper Mock"

            resolved_title = att.traceable_exam_name or att.meta_exam_name or att.report_exam_name or name_str

            items.append({
                "attempt_id": str(att.id),
                "exam_id": str(att.exam_id),
                "exam_code": exam_codes_by_id.get(att.exam_id),
                "exam_name": resolved_title,
                "mode": att.mode.value if hasattr(att.mode, "value") else str(att.mode),
                "status": att.status.value if hasattr(att.status, "value") else str(att.status),
                "total_score": att.total_score,
                "max_possible_score": att.max_possible_score,
                "total_questions": att.total_questions,
                "max_duration_seconds": att.max_duration_seconds,
                "started_at": att.started_at.isoformat() if att.started_at else None,
                "submitted_at": att.submitted_at.isoformat() if att.submitted_at else None,
            })

        result_dict = {"items": items, "total": total_count, "skip": skip, "limit": limit}
        await cache.set(cache_key, result_dict, ttl_seconds=120)
        return result_dict

    async def get_attempt_status_summary(self, user_id: int) -> Dict[str, Dict[str, Any]]:
        """Lightweight per-exam attempt status for catalog/listing pages (e.g. PYQ list).

        Unlike list_user_attempts, this skips report_metadata_json, exam-name
        resolution, and pagination entirely — it only returns the latest
        in-progress/completed attempt id and score per exam, for status badges.
        """
        from app.cache import get_cache, build_cache_key
        cache = get_cache()
        cache_key = build_cache_key("attempts:status-summary", str(user_id))
        cached_data = await cache.get(cache_key)
        if cached_data is not None:
            return cached_data

        stmt = (
            select(
                ExamAttempt.exam_id,
                ExamAttempt.id,
                ExamAttempt.status,
                ExamAttempt.total_score,
                ExamAttempt.max_possible_score,
            )
            .where(ExamAttempt.user_id == user_id)
            .order_by(col(ExamAttempt.created_at).desc())
        )
        res = await self.session.exec(stmt)
        rows = res.all()

        completed_statuses = {AttemptStatus.SUBMITTED, AttemptStatus.EVALUATED}
        summary: Dict[str, Dict[str, Any]] = {}
        for exam_id, attempt_id, att_status, total_score, max_score in rows:
            entry = summary.setdefault(str(exam_id), {})
            if att_status == AttemptStatus.IN_PROGRESS and "in_progress_attempt_id" not in entry:
                entry["in_progress_attempt_id"] = attempt_id
            elif att_status in completed_statuses and "completed_attempt_id" not in entry:
                entry["completed_attempt_id"] = attempt_id
                entry["total_score"] = total_score
                entry["max_possible_score"] = max_score

        # How far along each in-progress attempt is, for "x% done" on catalog cards
        in_progress_ids = [e["in_progress_attempt_id"] for e in summary.values() if "in_progress_attempt_id" in e]
        if in_progress_ids:
            progress_stmt = (
                select(
                    ExamQuestionResponse.attempt_id,
                    func.count(ExamQuestionResponse.id),
                    func.count(ExamQuestionResponse.selected_option_id),
                )
                .where(col(ExamQuestionResponse.attempt_id).in_(in_progress_ids))
                .group_by(ExamQuestionResponse.attempt_id)
            )
            progress = {aid: (total, answered) for aid, total, answered in (await self.session.exec(progress_stmt)).all()}
            for entry in summary.values():
                aid = entry.get("in_progress_attempt_id")
                if aid in progress:
                    total, answered = progress[aid]
                    entry["in_progress_answered"] = int(answered or 0)
                    entry["in_progress_total"] = int(total or 0)

        await cache.set(cache_key, summary, ttl_seconds=60)
        return summary

    async def get_attempt_result(self, attempt_id: int | str, user_id: int) -> Dict[str, Any]:
        """Parameter 14: Dedicated result view for a submitted/evaluated attempt."""
        attempt = await self._get_attempt_safe(attempt_id, user_id)
        if attempt.status == AttemptStatus.IN_PROGRESS:
            raise HTTPException(
                status_code=403, detail="ATTEMPT_IN_PROGRESS: Attempt is still active and has not been submitted."
            )

        if attempt.report_metadata_json:
            return attempt.report_metadata_json

        acc_pct = round((attempt.total_correct / max(1, attempt.total_questions)) * 100.0, 1)
        return {
            "attempt_id": str(attempt.id),
            "status": attempt.status,
            "mode": attempt.mode,
            "submitted_at": attempt.submitted_at,
            "submission_reason": attempt.submission_reason,
            "raw_score": attempt.total_score,
            "max_score": attempt.max_possible_score,
            "accuracy_percentage": acc_pct,
            "correct_count": attempt.total_correct,
            "incorrect_count": attempt.total_incorrect,
            "unattempted_count": attempt.total_unattempted,
            "evaluation_status": "PROCESSING" if attempt.status == AttemptStatus.SUBMITTED else "COMPLETED",
        }


    # --- Internal Helpers ---

    async def _get_attempt_safe(self, attempt_id: int | str, user_id: int) -> ExamAttempt:
        try:
            att_id = int(attempt_id)
        except (ValueError, TypeError):
            raise HTTPException(
                status_code=404, detail="ATTEMPT_NOT_FOUND: Invalid attempt ID."
            )
        attempt = await self.session.get(ExamAttempt, att_id)
        if not attempt or attempt.user_id != user_id:
            raise HTTPException(
                status_code=404, detail="ATTEMPT_NOT_FOUND: Exam attempt not found or unauthorized."
            )
        return attempt


    async def _compute_response_summary(self, attempt_id: int) -> ResponseSummary:
        resp_res = await self.session.exec(
            select(ExamQuestionResponse).where(ExamQuestionResponse.attempt_id == attempt_id)
        )
        responses = resp_res.all()

        ans = 0
        marked = 0
        unatt = 0

        for r in responses:
            if r.question_status in (
                QuestionResponseStatus.ANSWERED,
                QuestionResponseStatus.ANSWERED_AND_MARKED,
            ):
                ans += 1
            if r.question_status in (
                QuestionResponseStatus.MARKED_FOR_REVIEW,
                QuestionResponseStatus.ANSWERED_AND_MARKED,
            ):
                marked += 1
            if r.question_status == QuestionResponseStatus.UNVISITED:
                unatt += 1

        return ResponseSummary(
            answered_count=ans,
            marked_for_review_count=marked,
            unattempted_count=unatt,
            total=len(responses),
        )

    async def sync_guest_sessions(self, user_id: int, sessions_list: Any) -> Dict[str, Any]:
        """
        Synchronizes guest exam attempts saved in frontend localStorage into backend ExamAttempt database rows,
        records individual question responses, and triggers the full 12-matrix psychometric diagnostic analysis.
        """
        import asyncio
        from app.engine.post_submission_pipeline import run_post_submission_pipeline

        if isinstance(sessions_list, dict):
            sessions_list = sessions_list.get("sessions_payload") or sessions_list.get("sessions") or []

        if not isinstance(sessions_list, list) or not sessions_list:
            return {"status": "success", "synced_count": 0, "latest_attempt_id": None}

        # Fetch or default an active Exam
        exam_res = await self.session.exec(select(Exam).where(Exam.is_active == True))
        active_exam = exam_res.first()

        if not active_exam:
            exam_res_any = await self.session.exec(select(Exam))
            active_exam = exam_res_any.first()

        synced_count = 0
        latest_attempt = None

        # Batch preload QuestionOption mappings for all guest session responses needing label resolution
        guest_q_ids_needing_options = set()
        for item in sessions_list:
            raw_resps = item.get("responses") or []
            for r_item in raw_resps:
                q_id_raw = r_item.get("question_id")
                if not q_id_raw:
                    continue
                try:
                    q_id_val = int(q_id_raw)
                except (ValueError, TypeError):
                    continue
                opt_raw = r_item.get("selected_option_id")
                if opt_raw is not None:
                    try:
                        int(opt_raw)
                    except (ValueError, TypeError):
                        opt_str = str(opt_raw).strip().upper()
                        if opt_str in ("A", "B", "C", "D", "E"):
                            guest_q_ids_needing_options.add(q_id_val)

        # Marks for every question in the synced sessions (each paper's own scheme)
        guest_q_ids: Set[int] = set()
        for item in sessions_list:
            for r_item in item.get("responses") or []:
                try:
                    guest_q_ids.add(int(r_item.get("question_id")))
                except (ValueError, TypeError):
                    continue
        guest_marks: Dict[int, Tuple[float, float]] = {}
        if guest_q_ids:
            for q_id, q_pos, q_neg in (await self.session.exec(
                select(Question.id, Question.marks, Question.negative_marks).where(col(Question.id).in_(list(guest_q_ids)))
            )).all():
                guest_marks[q_id] = question_marks(q_pos, q_neg)

        guest_opt_label_map: Dict[Tuple[int, str], int] = {}
        if guest_q_ids_needing_options:
            guest_opt_stmt = select(QuestionOption).where(
                col(QuestionOption.question_id).in_(list(guest_q_ids_needing_options))
            )
            guest_opt_rows = (await self.session.exec(guest_opt_stmt)).all()
            for opt in guest_opt_rows:
                if opt.option_label and opt.id is not None and opt.question_id is not None:
                    guest_opt_label_map[(opt.question_id, opt.option_label.strip().upper())] = opt.id

        for item in sessions_list:
            t_exam = item.get("targetExam", "UPSC CSE")
            t_year = item.get("targetYear", "Target 2026")
            topic = item.get("topicName", "General Studies")
            subtopic = item.get("subtopicName", "")
            score = float(item.get("score", 0))
            max_score = float(item.get("totalMarksPossible", 10))
            correct = int(item.get("correctCount", 0))
            incorrect = int(item.get("incorrectCount", 0))
            unattempted = int(item.get("unattemptedCount", 0))
            accuracy = float(item.get("accuracy", 0))
            tot_q = int(item.get("totalQuestions", correct + incorrect + unattempted))
            time_spent = float(item.get("timeSpentSeconds", 0))

            created_dt = datetime.now(timezone.utc)
            if item.get("completedAt"):
                try:
                    created_dt = datetime.fromisoformat(str(item["completedAt"]).replace("Z", "+00:00"))
                except Exception:
                    pass

            meta = {
                "is_guest_synced": True,
                "topic_name": topic,
                "subtopic_name": subtopic,
                "target_exam": t_exam,
                "target_year": t_year,
                "accuracy": accuracy,
                "guest_session_id": item.get("id", "")
            }

            attempt = ExamAttempt(
                user_id=user_id,
                exam_id=active_exam.id if active_exam else None,
                status=AttemptStatus.SUBMITTED,
                mode=AttemptMode.EXAM,
                total_score=score,
                max_possible_score=max_score,
                time_spent_seconds=time_spent,
                total_questions_attempted=correct + incorrect,
                total_questions=tot_q,
                total_correct=correct,
                total_incorrect=incorrect,
                total_unattempted=unattempted,
                report_metadata_json=meta,
                created_at=created_dt,
                submitted_at=created_dt,
            )
            self.session.add(attempt)
            await self.session.flush()

            # Ingest question responses if available
            raw_resps = item.get("responses") or []
            for r_item in raw_resps:
                try:
                    q_id_raw = r_item.get("question_id")
                    if not q_id_raw:
                        continue
                    try:
                        q_id_val = int(q_id_raw)
                    except (ValueError, TypeError):
                        continue

                    opt_raw = r_item.get("selected_option_id")
                    opt_id_val = None
                    try:
                        opt_id_val = int(opt_raw)
                    except (ValueError, TypeError):
                        pass

                    if opt_id_val is None and opt_raw:
                        opt_str = str(opt_raw).strip().upper()
                        if opt_str in ("A", "B", "C", "D", "E"):
                            opt_id_val = guest_opt_label_map.get((q_id_val, opt_str))

                    is_corr = bool(r_item.get("is_correct", False))

                    resp_row = ExamQuestionResponse(
                        attempt_id=attempt.id,
                        question_id=q_id_val,
                        selected_option_id=opt_id_val,
                        question_status=QuestionResponseStatus.ANSWERED if opt_id_val else QuestionResponseStatus.UNVISITED,
                        is_correct=is_corr,
                        final_score=round(awarded(is_corr, bool(opt_id_val) or is_corr, *guest_marks.get(q_id_val, (UPSC_MARKS, UPSC_NEGATIVE))), 4),
                        time_taken_seconds=float(r_item.get("time_taken_seconds") or 60.0),
                        expected_time_seconds=float(r_item.get("expected_time_seconds") or 60.0),
                        is_switched=bool(r_item.get("is_switched", False)),
                        closeness_score_awarded=1.0 if is_corr else 0.0,
                        confidence_level=(
                            str(r_item.get("confidence_level"))
                            if opt_id_val and r_item.get("confidence_level") in {c.value for c in ConfidenceLevel}
                            else None
                        ),
                    )
                    self.session.add(resp_row)
                except Exception as r_err:
                    logger.warning(f"Error persisting synced guest question response: {r_err}")

            synced_count += 1
            latest_attempt = attempt

        await self.session.commit()

        # Trigger background 12-matrix pipeline evaluation for the synced attempt
        if latest_attempt:
            asyncio.create_task(run_post_submission_pipeline(latest_attempt.id))

        return {
            "status": "success",
            "synced_count": synced_count,
            "latest_attempt_id": str(latest_attempt.id) if latest_attempt else None,
        }

    async def _dashboard_behaviour(self, user_id: int) -> Dict[str, Any]:
        """Answering-behaviour summary across the user's answered questions in submitted tests (dashboard card).

        In-progress attempts are left out: correctness is only final once a test is submitted.
        first_try_correct_pct: correct without changing the answer.
        near_miss_pct: wrong, and the chosen option was a near-correct distractor (closeness 0.65-0.99).
        """
        from sqlmodel import func, case, and_
        from app.db.models.question import QuestionOption

        answered = col(ExamQuestionResponse.selected_option_id).is_not(None)
        stmt = (
            select(
                func.count(ExamQuestionResponse.id),
                func.sum(case(
                    (and_(col(ExamQuestionResponse.is_correct).is_(True), ExamQuestionResponse.option_switch_count == 0), 1),
                    else_=0,
                )),
                func.sum(case(
                    (and_(
                        col(ExamQuestionResponse.is_correct).is_(False),
                        col(QuestionOption.closeness_score) >= 0.65,
                        col(QuestionOption.closeness_score) < 0.99,
                    ), 1),
                    else_=0,
                )),
                func.sum(case(
                    (ExamQuestionResponse.visited_count > 1, ExamQuestionResponse.visited_count - 1),
                    else_=0,
                )),
                func.sum(ExamQuestionResponse.option_switch_count),
                func.avg(ExamQuestionResponse.time_taken_seconds),
            )
            .join(ExamAttempt, col(ExamQuestionResponse.attempt_id) == col(ExamAttempt.id))
            .join(QuestionOption, col(ExamQuestionResponse.selected_option_id) == col(QuestionOption.id), isouter=True)
            .where(
                ExamAttempt.user_id == user_id,
                col(ExamAttempt.status).in_([AttemptStatus.SUBMITTED, AttemptStatus.EVALUATED]),
                answered,
            )
        )
        row = (await self.session.exec(stmt)).first()
        answered_count = int(row[0] or 0) if row else 0
        if answered_count == 0:
            return {"answered": 0}

        def pct(n: Any) -> float:
            return round(int(n or 0) * 100.0 / answered_count, 1)

        return {
            "answered": answered_count,
            "first_try_correct_pct": pct(row[1]),
            "near_miss_pct": pct(row[2]),
            "revisits_per_10": round(int(row[3] or 0) * 10.0 / answered_count, 1),
            "answer_changes_per_10": round(int(row[4] or 0) * 10.0 / answered_count, 1),
            "avg_seconds_per_question": round(float(row[5] or 0), 1),
        }

    async def get_student_dashboard_stats(self, user_id: int) -> Dict[str, Any]:
        """
        Retrieves aggregate statistics and recent exam attempts for the student dashboard.
        """
        from app.cache import get_cache, build_cache_key
        cache = get_cache()
        cache_key = build_cache_key("analytics:student_dashboard_stats", str(user_id))

        cached_val = await cache.get(cache_key)
        if cached_val is not None:
            return cached_val

        from sqlmodel import func, case
        
        # 1. Aggregate Stats Query (Executes in DB, no JSON transfer)
        agg_stmt = select(
            func.count(ExamAttempt.id).label("total_exams"),
            func.sum(
                case((ExamAttempt.total_questions_attempted > 0, ExamAttempt.total_questions_attempted),
                     else_=(func.coalesce(ExamAttempt.total_correct, 0) + func.coalesce(ExamAttempt.total_incorrect, 0)))
            ).label("total_questions_attempted"),
            func.sum(func.coalesce(ExamAttempt.total_correct, 0)).label("total_correct"),
            func.sum(func.coalesce(ExamAttempt.total_questions, 0)).label("total_questions"),
            func.sum(func.coalesce(ExamAttempt.time_spent_seconds, 0)).label("total_time_seconds")
        ).where(ExamAttempt.user_id == user_id)
        
        agg_res = (await self.session.exec(agg_stmt)).first()
        
        total_exams = int(getattr(agg_res, "total_exams", 0) or 0)
        total_questions_attempted = int(getattr(agg_res, "total_questions_attempted", 0) or 0)
        total_correct = int(getattr(agg_res, "total_correct", 0) or 0)
        total_questions = int(getattr(agg_res, "total_questions", 0) or 0)
        total_time_seconds = int(getattr(agg_res, "total_time_seconds", 0) or 0)

        overall_accuracy = round((total_correct / total_questions_attempted) * 100, 1) if total_questions_attempted > 0 else 0.0

        # 2. Fetch only the 15 most recent attempts (Avoids downloading MBs of JSON for older attempts)
        recent_stmt = (
            select(ExamAttempt)
            .where(ExamAttempt.user_id == user_id)
            .order_by(col(ExamAttempt.created_at).desc())
            .limit(15)
        )
        recent_db_attempts = (await self.session.exec(recent_stmt)).all()

        recent_attempts = []
        for a in recent_db_attempts:
            meta = a.report_metadata_json or {}
            is_guest = bool(meta.get("is_guest_synced") or meta.get("guest_session_id"))
            is_practice = (a.mode == AttemptMode.PRACTICE) or is_guest or bool(meta.get("topic_name"))
            topic_desc = meta.get("subtopic_name") or meta.get("topic_name") or "General Studies"
            q_cnt = a.total_questions or (a.total_questions_attempted or 0)
            
            if is_guest:
                exam_display = f"Guest Practice: {topic_desc} ({q_cnt} Qs)"
            elif is_practice:
                exam_display = f"Practice Test: {topic_desc} ({q_cnt} Qs)"
            else:
                exam_display = meta.get("target_exam", "UPSC CSE Prelims")

            recent_attempts.append({
                "id": str(a.id),
                "examName": meta.get("traceable_exam_name") or meta.get("exam_name") or exam_display,
                "targetExam": meta.get("target_exam", "UPSC CSE"),
                "targetYear": meta.get("target_year", "Target 2026"),
                "topicName": topic_desc,
                "subtopicName": meta.get("subtopic_name", ""),
                "score": a.total_score,
                "totalMarksPossible": a.max_possible_score,
                "correctCount": a.total_correct,
                "incorrectCount": a.total_incorrect,
                "unattemptedCount": a.total_unattempted,
                "accuracy": meta.get("accuracy", round((a.total_correct / (a.total_questions_attempted or 1)) * 100, 1)),
                "totalQuestions": a.total_questions,
                "timeSpentSeconds": int(a.time_spent_seconds or 0),
                "isGuestSynced": bool(meta.get("is_guest_synced", False)),
                "createdAt": a.created_at.isoformat() if a.created_at else datetime.now(timezone.utc).isoformat(),
            })

        behaviour = await self._dashboard_behaviour(user_id)

        result = {
            "behaviour": behaviour,
            "totalExams": total_exams,
            "totalQuestionsAttempted": total_questions_attempted,
            "totalCorrect": total_correct,
            "totalQuestions": total_questions,
            "overallAccuracy": overall_accuracy,
            "totalTimeSeconds": total_time_seconds,
            "recentAttempts": recent_attempts,
        }
        await cache.set(cache_key, result, ttl_seconds=900)
        return result

