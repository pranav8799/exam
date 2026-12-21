"""Translation tracker, cost estimate and backfill runs (Admin -> Translations).

Translation is manual only: nothing translates on upload, on a schedule or when a student opens a paper.
An admin opens Admin -> Translations, sees what is translated and what is left, checks the estimated cost,
and starts a run (all papers, or the ones picked), optionally with a spending cap. One run at a time.

- tracker(): the funnel (papers uploaded -> extracted -> questions -> translated per language) and, per
  paper and language, the texts still to translate with their size and estimated cost.
- estimate_cost(): tokens and rupees for a number of texts/characters, from the model's price list and the
  output/input ratio seen in past translation requests (llm_usage_events).
- TranslationRunner: creates a run (translation_runs row), executes it paper by paper through
  QuestionTranslationService.translate_exam, saves progress and spend after each paper, and stops when
  - Gemini says the account is out of credit or the key is invalid (no retries: see TranslationAborted),
  - the admin presses Stop, or
  - the run's spending cap is reached.
  Everything translated before the stop is kept; the next run continues with what is still missing.

Runs execute in the API process as a background task (like the search-index runs). A run whose heartbeat
stops for STALE_AFTER (the API restarted) is closed as interrupted when the page next asks.
"""
import math
import time
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Dict, Iterable, List, Optional, Tuple

from sqlalchemy import String, and_, cast, func, or_
from sqlalchemy.orm import aliased
from sqlmodel import col, select
from sqlmodel.ext.asyncio.session import AsyncSession

from app.config.logger import setup_logger
from app.config.settings import get_settings
from app.core.languages import get_active_translation_languages, normalize_language
from app.db.models import (
    Exam, LanguageCode, OptionTranslation, Passage, PassageTranslation, Question, QuestionOption,
    QuestionTranslation,
)
from app.db.models.enums import ExamStatus, QuestionStatus
from app.db.models.explanation import QuestionExplanation
from app.db.models.llm_usage import LlmUsageEvent
from app.db.models.ops import TranslationRun
from app.services.gemini_api_translation_service import GeminiApiTranslationService, TranslationAborted
from app.services.translation_coverage_service import coverage, is_english_copy

logger = setup_logger("TranslationRuns")

STATUS_QUEUED, STATUS_RUNNING = "queued", "running"
STATUS_SUCCEEDED, STATUS_WARNING, STATUS_STOPPED, STATUS_FAILED = "succeeded", "warning", "stopped", "failed"
ACTIVE_STATUSES = (STATUS_QUEUED, STATUS_RUNNING)
STALE_AFTER = timedelta(minutes=10)

PARTS = ("all", "questions", "explanations")
KINDS = ("questions", "options", "passages", "explanations", "analyses")
QUESTION_KINDS = ("questions", "options", "passages")
EXPLANATION_KINDS = ("explanations", "analyses")

# Estimate model: English is about 4 characters a token; every request also sends the instructions
# (about 300 tokens); requests hold at most 25 texts / 12,000 characters (GeminiApiTranslationService).
CHARS_PER_TOKEN = 4.0
PROMPT_TOKENS_PER_REQUEST = 300
ITEMS_PER_REQUEST = 25
CHARS_PER_REQUEST = 12000
# Output tokens (Hindi/Marathi text plus the model's thinking) per input token, before there is history
DEFAULT_OUTPUT_RATIO = 2.0
MIN_HISTORY_REQUESTS = 20
ESTIMATE_LOW, ESTIMATE_HIGH = 0.7, 1.5
STOP_CHECK_SECONDS = 5.0


class RunAlreadyActive(Exception):
    def __init__(self, run_id: int):
        super().__init__(f"Translation run #{run_id} is still in progress. Wait for it or stop it first.")
        self.run_id = run_id


class TranslationDisabled(Exception):
    pass


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _aware(dt: Optional[datetime]) -> Optional[datetime]:
    if dt is None:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _usd_to_inr() -> float:
    return float(get_settings().LLM_USD_TO_INR or 0)


def target_languages(requested: Optional[Iterable[str]] = None) -> List[Tuple[str, str]]:
    """(iso, enum) of the active languages other than English, limited to `requested` when given."""
    active = [(l.code, l.enum_name) for l in get_active_translation_languages() if l.code != "en"]
    if not requested:
        return active
    wanted = {normalize_language(code)[0] for code in requested}
    return [pair for pair in active if pair[0] in wanted]


def _live():
    return and_(col(Question.status) != QuestionStatus.REJECTED, ~col(Exam.code).like("DYN_%"))


# -- what is left -------------------------------------------------------------------------------------

Remaining = Dict[int, Dict[str, Dict[str, Dict[str, int]]]]  # exam_id -> lang -> kind -> {items, chars}


def _add(out: Remaining, exam_id: int, lang: str, kind: str, items: int, chars: int) -> None:
    if not items:
        return
    slot = out.setdefault(int(exam_id), {}).setdefault(lang, {}).setdefault(kind, {"items": 0, "chars": 0})
    slot["items"] += int(items)
    slot["chars"] += int(chars or 0)


async def remaining_work(session: AsyncSession, exam_ids: Optional[List[int]] = None,
                         languages: Optional[Iterable[str]] = None) -> Remaining:
    """Per paper, language and kind: how many English texts a run would translate, and their characters.

    Matches what a run does: a text counts when the language has no row for it, or its row is a copy of the
    English with English words in it (a failed translation)."""
    out: Remaining = {}
    scope = (lambda stmt: stmt.where(col(Question.exam_id).in_(exam_ids))) if exam_ids else (lambda stmt: stmt)

    for iso, enum in target_languages(languages):
        lang = LanguageCode[enum]

        # Question text and option text: missing rows (SQL), then copies of the English (checked in Python)
        for kind, model, key, text_col, parent in (
            ("questions", QuestionTranslation, "question_id", "question_text", None),
            ("options", OptionTranslation, "option_id", "option_text", QuestionOption),
        ):
            en, tgt = aliased(model), aliased(model)
            en_key, tgt_key = getattr(en, key), getattr(tgt, key)
            en_text, tgt_text = getattr(en, text_col), getattr(tgt, text_col)

            def joined(stmt):
                if parent is not None:
                    stmt = stmt.join(QuestionOption, col(QuestionOption.id) == en_key).join(
                        Question, col(Question.id) == col(QuestionOption.question_id))
                else:
                    stmt = stmt.join(Question, col(Question.id) == en_key)
                return scope(stmt.join(Exam, col(Exam.id) == col(Question.exam_id)).outerjoin(
                    tgt, and_(tgt_key == en_key, col(tgt.language) == lang)
                ).where(_live(), col(en.language) == LanguageCode.ENGLISH, func.length(func.trim(en_text)) > 0))

            absent = joined(select(Question.exam_id, func.count(), func.coalesce(func.sum(func.length(en_text)), 0))
                            .select_from(en)).where(col(tgt.id).is_(None)).group_by(Question.exam_id)
            for exam_id, n, chars in (await session.exec(absent)).all():
                _add(out, exam_id, iso, kind, n, chars)
            copies = joined(select(Question.exam_id, en_text, tgt_text).select_from(en)).where(tgt_text == en_text)
            for exam_id, english, translated in (await session.exec(copies)).all():
                if is_english_copy(translated, english):
                    _add(out, exam_id, iso, kind, 1, len(english))

        # Passages (reading comprehension)
        p_en, p_tgt = aliased(PassageTranslation), aliased(PassageTranslation)
        stmt = (
            select(Passage.exam_id, func.count(), func.coalesce(func.sum(func.length(p_en.passage_text)), 0))
            .select_from(p_en)
            .join(Passage, col(Passage.id) == col(p_en.passage_id))
            .join(Exam, col(Exam.id) == col(Passage.exam_id))
            .outerjoin(p_tgt, and_(col(p_tgt.passage_id) == col(p_en.passage_id), col(p_tgt.language) == lang))
            .where(~col(Exam.code).like("DYN_%"), col(p_en.language) == LanguageCode.ENGLISH,
                   func.length(func.trim(p_en.passage_text)) > 0, col(p_tgt.id).is_(None))
            .group_by(Passage.exam_id)
        )
        if exam_ids:
            stmt = stmt.where(col(Passage.exam_id).in_(exam_ids))
        for exam_id, n, chars in (await session.exec(stmt)).all():
            _add(out, exam_id, iso, "passages", n, chars)

        # Explanations: every text field and list item of an English explanation with no row in the language
        e_en, e_tgt = aliased(QuestionExplanation), aliased(QuestionExplanation)
        size = (
            func.length(func.coalesce(e_en.detailed_solution, "")) + func.length(func.coalesce(e_en.core_concept, ""))
            + func.length(func.coalesce(e_en.common_mistake, "")) + func.length(func.coalesce(e_en.reverse_logic, ""))
            + func.length(func.coalesce(cast(e_en.common_traps_json, String), ""))
            + func.length(func.coalesce(cast(e_en.key_takeaways_json, String), ""))
        )
        stmt = scope(
            select(Question.exam_id, func.count(), func.coalesce(func.sum(size), 0))
            .select_from(e_en)
            .join(Question, col(Question.id) == col(e_en.question_id))
            .join(Exam, col(Exam.id) == col(Question.exam_id))
            .outerjoin(e_tgt, and_(col(e_tgt.question_id) == col(e_en.question_id), col(e_tgt.language) == lang))
            .where(_live(), col(e_en.language) == LanguageCode.ENGLISH,
                   func.length(func.trim(e_en.detailed_solution)) > 0, col(e_tgt.id).is_(None))
            .group_by(Question.exam_id)
        )
        for exam_id, n, chars in (await session.exec(stmt)).all():
            _add(out, exam_id, iso, "explanations", n, chars)

        # Option analyses ("why this option is tempting") not yet in the language
        a_en, a_tgt = aliased(OptionTranslation), aliased(OptionTranslation)
        stmt = scope(
            select(Question.exam_id, func.count(), func.coalesce(func.sum(func.length(a_en.distractor_analysis)), 0))
            .select_from(a_en)
            .join(QuestionOption, col(QuestionOption.id) == col(a_en.option_id))
            .join(Question, col(Question.id) == col(QuestionOption.question_id))
            .join(Exam, col(Exam.id) == col(Question.exam_id))
            .outerjoin(a_tgt, and_(col(a_tgt.option_id) == col(a_en.option_id), col(a_tgt.language) == lang))
            .where(_live(), col(a_en.language) == LanguageCode.ENGLISH,
                   func.length(func.trim(a_en.distractor_analysis)) > 0,
                   or_(col(a_tgt.id).is_(None), col(a_tgt.distractor_analysis).is_(None),
                       func.length(func.trim(a_tgt.distractor_analysis)) == 0))
            .group_by(Question.exam_id)
        )
        for exam_id, n, chars in (await session.exec(stmt)).all():
            _add(out, exam_id, iso, "analyses", n, chars)
    return out


def _kinds_for(parts: str) -> Tuple[str, ...]:
    if parts == "questions":
        return QUESTION_KINDS
    if parts == "explanations":
        return EXPLANATION_KINDS
    return KINDS


def sum_remaining(remaining: Remaining, parts: str = "all", exam_ids: Optional[Iterable[int]] = None) -> Dict[str, Any]:
    """Totals by language and kind, plus the (items, chars) groups the estimate needs."""
    kinds = _kinds_for(parts)
    wanted = set(exam_ids) if exam_ids else None
    by_language: Dict[str, Dict[str, Dict[str, int]]] = {}
    groups: List[Tuple[int, int]] = []
    items = chars = 0
    for exam_id, langs in remaining.items():
        if wanted is not None and exam_id not in wanted:
            continue
        for lang, kinds_map in langs.items():
            for kind, v in kinds_map.items():
                if kind not in kinds:
                    continue
                slot = by_language.setdefault(lang, {}).setdefault(kind, {"items": 0, "chars": 0})
                slot["items"] += v["items"]
                slot["chars"] += v["chars"]
                items += v["items"]
                chars += v["chars"]
                groups.append((v["items"], v["chars"]))
    return {"items": items, "chars": chars, "by_language": by_language, "groups": groups}


# -- cost ---------------------------------------------------------------------------------------------

async def calibration(session: AsyncSession) -> Dict[str, Any]:
    """Output tokens per input token seen in past successful translation requests (thinking included)."""
    row = (await session.exec(
        select(func.count(), func.coalesce(func.sum(LlmUsageEvent.input_tokens), 0),
               func.coalesce(func.sum(LlmUsageEvent.output_tokens + LlmUsageEvent.thinking_tokens), 0))
        .where(LlmUsageEvent.feature == "translation", LlmUsageEvent.status == "ok")
    )).one()
    n, inp, out = int(row[0] or 0), int(row[1] or 0), int(row[2] or 0)
    if n >= MIN_HISTORY_REQUESTS and inp > 0:
        ratio = min(6.0, max(0.5, out / inp))
        return {"output_ratio": round(ratio, 2), "source": f"measured from {n:,} past translation requests"}
    return {"output_ratio": DEFAULT_OUTPUT_RATIO,
            "source": "default (fewer than 20 past translation requests to measure from)"}


def estimate_cost(groups: List[Tuple[int, int]], calib: Dict[str, Any]) -> Dict[str, Any]:
    """Requests, tokens and cost (USD and INR, with a low-high range) for (items, chars) groups."""
    from app.llm.usage import MODEL_PRICES_USD_PER_M, compute_cost_usd

    model = get_settings().GEMINI_TRANSLATION_MODEL
    items = sum(g[0] for g in groups)
    chars = sum(g[1] for g in groups)
    requests = sum(max(math.ceil(i / ITEMS_PER_REQUEST), math.ceil(c / CHARS_PER_REQUEST)) for i, c in groups if i)
    text_tokens = chars / CHARS_PER_TOKEN
    input_tokens = int(text_tokens + requests * PROMPT_TOKENS_PER_REQUEST)
    output_tokens = int(text_tokens * float(calib.get("output_ratio") or DEFAULT_OUTPUT_RATIO))
    usd = compute_cost_usd(model, input_tokens=input_tokens, cached_tokens=0, output_tokens=output_tokens, thinking_tokens=0) if items else 0.0
    rate = _usd_to_inr()
    prices = MODEL_PRICES_USD_PER_M.get(model) or {}
    return {
        "model": model,
        "items": items,
        "chars": chars,
        "requests": requests,
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "usd": round(usd, 4),
        "inr": round(usd * rate, 2),
        "inr_low": round(usd * rate * ESTIMATE_LOW, 2),
        "inr_high": round(usd * rate * ESTIMATE_HIGH, 2),
        "usd_to_inr": rate,
        "price_usd_per_million": {"input": prices.get("input"), "output": prices.get("output")},
        "output_ratio": calib.get("output_ratio"),
        "ratio_source": calib.get("source"),
    }


async def spend_summary(session: AsyncSession) -> Dict[str, Any]:
    """What translation has cost (llm_usage_events): today, 7 and 30 days, all time; and recent errors."""
    now = _now()
    windows = {"today": now.replace(hour=0, minute=0, second=0, microsecond=0),
               "last_7_days": now - timedelta(days=7), "last_30_days": now - timedelta(days=30)}
    out: Dict[str, Any] = {}
    base = (LlmUsageEvent.feature == "translation",)
    for name, since in list(windows.items()) + [("all_time", None)]:
        stmt = select(func.coalesce(func.sum(LlmUsageEvent.cost_inr), 0), func.count()).where(*base, LlmUsageEvent.status == "ok")
        if since is not None:
            stmt = stmt.where(col(LlmUsageEvent.created_at) >= since)
        inr, n = (await session.exec(stmt)).one()
        out[name] = {"inr": round(float(inr or 0), 2), "requests": int(n or 0)}
    errors = (await session.exec(
        select(func.count()).where(*base, LlmUsageEvent.status == "error",
                                   col(LlmUsageEvent.created_at) >= now - timedelta(hours=24))
    )).one()
    out["errors_last_24h"] = int(errors or 0)
    return out


# -- tracker ------------------------------------------------------------------------------------------

async def funnel(session: AsyncSession, cov: Dict[str, Any]) -> Dict[str, Any]:
    real = ~col(Exam.code).like("DYN_%")
    papers = int((await session.exec(select(func.count(Exam.id)).where(real))).one() or 0)
    with_pdf = int((await session.exec(select(func.count(Exam.id)).where(real, col(Exam.pdf_path).is_not(None)))).one() or 0)
    published = int((await session.exec(select(func.count(Exam.id)).where(real, Exam.status == ExamStatus.PUBLISHED))).one() or 0)
    q_published = int((await session.exec(
        select(func.count(Question.id)).join(Exam, col(Exam.id) == col(Question.exam_id))
        .where(_live(), Question.status == QuestionStatus.PUBLISHED)
    )).one() or 0)
    passages = int((await session.exec(
        select(func.count(Passage.id)).join(Exam, col(Exam.id) == col(Passage.exam_id)).where(real)
    )).one() or 0)
    en = cov["totals"]["by_language"].get("en", {})
    rows = cov["exams"]
    return {
        "papers": papers,
        "papers_with_pdf": with_pdf,
        "papers_with_questions": len(rows),
        "papers_published": published,
        "questions": cov["totals"]["questions"],
        "questions_published": q_published,
        "options": cov["totals"]["options"],
        "passages": passages,
        "explanations": en.get("explanations", 0),
        "analyses": en.get("analyses", 0),
    }


async def tracker(session: AsyncSession) -> Dict[str, Any]:
    """Everything the Translations page shows: coverage, funnel, what is left, estimate, spend, runs."""
    settings = get_settings()
    cov = await coverage(session)
    remaining = await remaining_work(session)
    calib = await calibration(session)

    papers_done = papers_partial = papers_untouched = 0
    for row in cov["exams"]:
        mine = remaining.get(row["exam_id"], {})
        totals = sum_remaining({row["exam_id"]: mine})
        row["remaining"] = totals["by_language"]
        row["remaining_items"] = totals["items"]
        row["remaining_chars"] = totals["chars"]
        row["estimate_inr"] = estimate_cost(totals["groups"], calib)["inr"] if totals["items"] else 0.0
        translated_any = any(v.get("questions", 0) for code, v in row["by_language"].items() if code != "en")
        if totals["items"] == 0:
            papers_done += 1
        elif translated_any:
            papers_partial += 1
        else:
            papers_untouched += 1
    cov["exams"].sort(key=lambda r: (-r["remaining_items"], r["name"] or ""))

    estimates = {}
    for parts in PARTS:
        totals = sum_remaining(remaining, parts)
        estimates[parts] = {**estimate_cost(totals["groups"], calib), "by_language": totals["by_language"]}

    runner = TranslationRunner()
    active = await runner.active_run(session)
    recent = (await session.exec(select(TranslationRun).order_by(col(TranslationRun.id).desc()).limit(10))).all()
    return {
        **cov,
        "funnel": {**await funnel(session, cov), "papers_fully_translated": papers_done,
                   "papers_partly_translated": papers_partial, "papers_not_translated": papers_untouched},
        "estimate": estimates,
        "spend": await spend_summary(session),
        "settings": {
            "enabled": bool(settings.ENABLE_TRANSLATION_PIPELINE),
            "has_api_key": bool(settings.GEMINI_API_KEY),
            "model": settings.GEMINI_TRANSLATION_MODEL,
            "usd_to_inr": _usd_to_inr(),
        },
        "active_run": run_to_dict(active),
        "recent_runs": [run_to_dict(r) for r in recent],
    }


async def estimate_for(session: AsyncSession, exam_ids: Optional[List[int]] = None,
                       languages: Optional[List[str]] = None, parts: str = "all") -> Dict[str, Any]:
    remaining = await remaining_work(session, exam_ids=exam_ids or None, languages=languages)
    totals = sum_remaining(remaining, parts)
    papers = sorted(e for e, langs in remaining.items()
                    if any(k in _kinds_for(parts) for kinds in langs.values() for k in kinds))
    return {**estimate_cost(totals["groups"], await calibration(session)),
            "by_language": totals["by_language"], "papers": len(papers), "exam_ids": papers}


def run_to_dict(run: Optional[TranslationRun]) -> Optional[Dict[str, Any]]:
    if run is None:
        return None
    iso = lambda d: _aware(d).isoformat() if d else None  # noqa: E731
    return {
        "id": run.id, "status": run.status, "trigger": run.trigger,
        "triggered_by_id": run.triggered_by_id, "triggered_by_email": run.triggered_by_email,
        "options": run.options or {}, "estimate": run.estimate or {}, "progress": run.progress or {},
        "summary": run.summary or {}, "error_code": run.error_code, "error_message": run.error_message,
        "stop_requested": bool(run.stop_requested),
        "created_at": iso(run.created_at), "started_at": iso(run.started_at),
        "heartbeat_at": iso(run.heartbeat_at), "finished_at": iso(run.finished_at),
    }


# -- runs ---------------------------------------------------------------------------------------------

class TranslationRunner:
    def __init__(self, session_factory=None, translator_factory: Optional[Callable[..., Any]] = None):
        if session_factory is None:
            from app.db.session import async_session_factory
            session_factory = async_session_factory
        self.session_factory = session_factory
        self.translator_factory = translator_factory or (lambda: GeminiApiTranslationService())

    async def active_run(self, session: AsyncSession) -> Optional[TranslationRun]:
        """The run in progress, if any. One whose heartbeat stopped (API restarted) is closed as interrupted."""
        runs = (await session.exec(
            select(TranslationRun).where(col(TranslationRun.status).in_(ACTIVE_STATUSES)).order_by(col(TranslationRun.id))
        )).all()
        active = None
        for run in runs:
            last_seen = _aware(run.heartbeat_at or run.started_at or run.created_at)
            if last_seen and _now() - last_seen > STALE_AFTER:
                run.status, run.error_code = STATUS_FAILED, "interrupted"
                run.error_message = ("The run stopped without finishing (the API restarted or was redeployed). "
                                     "Everything translated so far is saved; start a new run to continue.")
                run.finished_at = _now()
                session.add(run)
            else:
                active = run
        if runs:
            await session.commit()
        return active

    async def create_run(self, user: Any = None, exam_ids: Optional[List[int]] = None,
                         languages: Optional[List[str]] = None, parts: str = "all",
                         budget_inr: Optional[float] = None) -> TranslationRun:
        settings = get_settings()
        if not settings.ENABLE_TRANSLATION_PIPELINE:
            raise TranslationDisabled("Translation is switched off (ENABLE_TRANSLATION_PIPELINE=false on the API service).")
        if not settings.GEMINI_API_KEY:
            raise TranslationDisabled("GEMINI_API_KEY is not set on the API service, so nothing can be translated.")
        if parts not in PARTS:
            raise ValueError(f"parts must be one of {PARTS}")
        langs = [iso for iso, _ in target_languages(languages)]
        if not langs:
            raise ValueError("No translation language selected.")
        async with self.session_factory() as session:
            active = await self.active_run(session)
            if active is not None:
                raise RunAlreadyActive(active.id)
            estimate = await estimate_for(session, exam_ids=exam_ids, languages=langs, parts=parts)
            run = TranslationRun(
                status=STATUS_QUEUED, trigger="admin",
                triggered_by_id=getattr(user, "id", None), triggered_by_email=getattr(user, "email", None),
                options={"exam_ids": exam_ids or None, "languages": langs, "parts": parts,
                         "budget_inr": float(budget_inr) if budget_inr else None},
                estimate={k: v for k, v in estimate.items() if k != "exam_ids"},
                progress={"exam_ids": estimate["exam_ids"]},
            )
            session.add(run)
            await session.commit()
            await session.refresh(run)
            # Two starts at the same instant both pass the check above: the older run wins
            first = (await session.exec(
                select(TranslationRun).where(col(TranslationRun.status).in_(ACTIVE_STATUSES))
                .order_by(col(TranslationRun.id)).limit(1)
            )).first()
            if first is not None and first.id != run.id:
                await session.delete(run)
                await session.commit()
                raise RunAlreadyActive(first.id)
        _log_event("TRANSLATION_RUN_STARTED",
                   f"Translation run #{run.id} started by {getattr(user, 'email', None) or 'an admin'}: "
                   f"{estimate['papers']} paper(s), {estimate['items']:,} text(s), languages {', '.join(langs)}, "
                   f"estimated ₹{estimate['inr_low']:,.0f}–₹{estimate['inr_high']:,.0f}"
                   + (f", cap ₹{float(budget_inr):,.0f}" if budget_inr else ", no cap") + ".",
                   details={"run_id": run.id, "options": run.options, "estimate_inr": estimate["inr"]})
        return run

    async def request_stop(self, run_id: int) -> Optional[TranslationRun]:
        async with self.session_factory() as session:
            run = await session.get(TranslationRun, run_id)
            if run is None:
                return None
            if run.status in ACTIVE_STATUSES:
                run.stop_requested = True
                if run.status == STATUS_QUEUED:
                    run.status, run.finished_at = STATUS_STOPPED, _now()
                    run.error_code, run.error_message = "stopped", "Stopped by an admin before it started."
                session.add(run)
                await session.commit()
                await session.refresh(run)
            return run

    async def execute(self, run_id: int) -> Optional[TranslationRun]:
        """Runs the translation. Never raises: the outcome is stored on the run."""
        async with self.session_factory() as session:
            run = await session.get(TranslationRun, run_id)
            if run is None or run.status != STATUS_QUEUED:
                return run
            run.status, run.started_at, run.heartbeat_at = STATUS_RUNNING, _now(), _now()
            session.add(run)
            await session.commit()
            options = dict(run.options or {})
            exam_ids: List[int] = list((run.progress or {}).get("exam_ids") or [])

        rate = _usd_to_inr()
        budget = options.get("budget_inr")
        parts = options.get("parts") or "all"
        langs = options.get("languages") or []
        translator = self.translator_factory()
        progress: Dict[str, Any] = {
            "exam_ids": exam_ids, "exams_total": len(exam_ids), "exams_done": 0, "exams_failed": 0,
            "current_exam": None, "texts_added": 0, "explanations_added": 0, "analyses_added": 0,
            "spent_inr": 0.0, "requests_ok": 0, "requests_failed": 0, "papers": [],
        }
        state = {"last_check": 0.0}

        def spent_inr() -> float:
            return round(float(getattr(translator, "spent_usd", 0.0) or 0.0) * rate, 2)

        async def should_stop() -> Optional[Tuple[str, str]]:
            spent = spent_inr()
            if budget and spent >= float(budget):
                return ("budget", f"Spending cap of ₹{float(budget):,.0f} reached (₹{spent:,.2f} spent). "
                                  "Start a new run to continue.")
            if time.monotonic() - state["last_check"] < STOP_CHECK_SECONDS:
                return None
            state["last_check"] = time.monotonic()
            async with self.session_factory() as s:
                current = await s.get(TranslationRun, run_id)
                stop = bool(current and current.stop_requested)
                if current is not None:
                    current.heartbeat_at = _now()
                    current.progress = {**progress, "spent_inr": spent}
                    s.add(current)
                    await s.commit()
            return ("stopped", "Stopped by an admin. Everything translated before the stop is saved.") if stop else None

        if hasattr(translator, "should_stop"):
            translator.should_stop = should_stop

        from app.services.translation_service import QuestionTranslationService

        names = await self._exam_names(exam_ids)
        error: Optional[Tuple[str, str]] = None
        try:
            for exam_id in exam_ids:
                reason = await should_stop()
                if reason:
                    raise TranslationAborted(*reason)
                progress["current_exam"] = {"id": exam_id, "name": names.get(exam_id)}
                await self._save(run_id, progress, spent_inr(), translator)
                entry = {"exam_id": exam_id, "name": names.get(exam_id), "status": "done"}
                try:
                    result = await QuestionTranslationService(None, translator).translate_exam(
                        exam_id, target_languages=langs, task_id=f"translation-run-{run_id}",
                        include_questions=parts in ("all", "questions"),
                        include_explanations=parts in ("all", "explanations"),
                    )
                    entry.update(texts_added=int(result.get("translations_added", 0) or 0),
                                 explanations_added=int(result.get("explanations_added", 0) or 0),
                                 analyses_added=int(result.get("analyses_added", 0) or 0))
                    progress["texts_added"] += entry["texts_added"]
                    progress["explanations_added"] += entry["explanations_added"]
                    progress["analyses_added"] += entry["analyses_added"]
                    progress["exams_done"] += 1
                except TranslationAborted:
                    raise
                except Exception as err:  # one broken paper must not stop the others
                    logger.error(f"Translation run #{run_id}: paper #{exam_id} failed: {err}", exc_info=True)
                    entry.update(status="failed", error=f"{type(err).__name__}: {str(err)[:300]}")
                    progress["exams_failed"] += 1
                progress["papers"] = (progress["papers"] + [entry])[-300:]
            progress["current_exam"] = None
        except TranslationAborted as stop:
            error = (stop.code, stop.message)
        except Exception as err:
            logger.exception(f"Translation run #{run_id} failed unexpectedly")
            error = ("unexpected", f"Unexpected error: {type(err).__name__}: {str(err)[:400]}")

        progress["spent_inr"] = spent_inr()
        progress["requests_ok"] = int(getattr(translator, "requests_ok", 0) or 0)
        progress["requests_failed"] = int(getattr(translator, "requests_failed", 0) or 0)
        if error is None:
            status = STATUS_WARNING if progress["exams_failed"] else STATUS_SUCCEEDED
        else:
            status = STATUS_STOPPED if error[0] in ("stopped", "budget") else STATUS_FAILED
        summary = {
            "papers_done": progress["exams_done"], "papers_failed": progress["exams_failed"],
            "papers_total": progress["exams_total"], "texts_added": progress["texts_added"],
            "explanations_added": progress["explanations_added"], "analyses_added": progress["analyses_added"],
            "spent_inr": progress["spent_inr"], "requests_ok": progress["requests_ok"],
            "requests_failed": progress["requests_failed"],
            "input_tokens": int(getattr(translator, "input_tokens", 0) or 0),
            "output_tokens": int(getattr(translator, "output_tokens", 0) or 0),
        }
        if progress["exams_failed"]:
            summary["warning"] = f"{progress['exams_failed']} paper(s) failed; see the paper list. They are retried by the next run."
        run = await self._finish(run_id, status, progress, summary, error)
        level = "INFO" if status == STATUS_SUCCEEDED else ("WARNING" if status in (STATUS_WARNING, STATUS_STOPPED) else "ERROR")
        _log_event(f"TRANSLATION_RUN_{status.upper()}",
                   f"Translation run #{run_id} {status}: {progress['exams_done']}/{progress['exams_total']} paper(s), "
                   f"{progress['texts_added']:,} text(s) + {progress['explanations_added'] + progress['analyses_added']:,} "
                   f"explanation/analysis text(s) added, ₹{progress['spent_inr']:,.2f} spent"
                   + (f". {error[1]}" if error else "."),
                   level=level, details={"run_id": run_id, "summary": summary, "error_code": error[0] if error else None})
        return run

    async def _exam_names(self, exam_ids: List[int]) -> Dict[int, str]:
        if not exam_ids:
            return {}
        async with self.session_factory() as session:
            rows = (await session.exec(select(Exam.id, Exam.name).where(col(Exam.id).in_(exam_ids)))).all()
        return {int(i): n for i, n in rows}

    async def _save(self, run_id: int, progress: Dict[str, Any], spent: float, translator: Any) -> None:
        async with self.session_factory() as session:
            run = await session.get(TranslationRun, run_id)
            if run is None:
                return
            run.heartbeat_at = _now()
            run.progress = {**progress, "spent_inr": spent,
                            "requests_ok": int(getattr(translator, "requests_ok", 0) or 0),
                            "requests_failed": int(getattr(translator, "requests_failed", 0) or 0)}
            session.add(run)
            await session.commit()

    async def _finish(self, run_id: int, status: str, progress: Dict[str, Any], summary: Dict[str, Any],
                      error: Optional[Tuple[str, str]]) -> Optional[TranslationRun]:
        async with self.session_factory() as session:
            run = await session.get(TranslationRun, run_id)
            if run is None:
                return None
            run.status, run.progress, run.summary = status, progress, summary
            run.finished_at = run.heartbeat_at = _now()
            if error:
                run.error_code, run.error_message = error
            session.add(run)
            await session.commit()
            await session.refresh(run)
            return run


def _log_event(event: str, message: str, level: str = "INFO", details: Optional[Dict[str, Any]] = None) -> None:
    from app.services.app_log_service import log_event
    log_event(event, message, level=level, category="translation", details=details, logger_name="TranslationRuns")
