"""
Exam Question Translation Pipeline Service.
Translates all question stems, options, and passages for an exam into the active translation
languages (TRANSLATION_LANGUAGES, default English/Hindi/Marathi) through the Gemini Developer API.
Provides real-time PipelineRun progress tracking per paper. Runs only inside a translation run an
admin starts (translation_backfill_service); nothing calls it on upload, on a schedule or for students.
"""

import asyncio
from datetime import datetime, timezone
from typing import Optional, List, Dict, Set, Tuple, Any
from sqlmodel import select, col
from sqlmodel.ext.asyncio.session import AsyncSession

from app.config.logger import setup_logger, TaskLoggerAdapter
from app.config.settings import get_settings
from app.db.session import managed_async_session, with_db_retry
from app.llm.usage import llm_usage_scope
from app.db.models import (
    Exam,
    Question,
    QuestionOption,
    Passage,
    QuestionTranslation,
    OptionTranslation,
    PassageTranslation,
    LanguageCode,
)
from app.db.models.enums import QuestionStatus
from app.db.models.pipeline_run import PipelineRun
from app.core.languages import (
    get_active_translation_languages,
    is_active_translation_language,
    normalize_language,
    SUPPORTED_LANGUAGES_LIST,
)
from app.services.gemini_api_translation_service import GeminiApiTranslationService, TranslationAborted
from app.cache import invalidate_exam_cache, invalidate_pipeline_status_cache

logger = setup_logger("TranslationPipeline")


class QuestionTranslationService:
    def __init__(
        self,
        session: Optional[AsyncSession] = None,
        translation_service: Optional[Any] = None,
    ):
        self.session = session
        self.settings = get_settings()
        # Tests pass a fake translator; everything else uses the Gemini Developer API
        self.translator = translation_service or GeminiApiTranslationService()

    async def _get_or_create_pipeline_run(
        self, sess: AsyncSession, exam_id: int
    ) -> PipelineRun:
        query = select(PipelineRun).where(
            PipelineRun.exam_id == exam_id,
            PipelineRun.pipeline_type == "QUESTION_TRANSLATION",
        )
        res = await sess.exec(query)
        run = res.first()
        if not run:
            run = PipelineRun(
                exam_id=exam_id,
                pipeline_type="QUESTION_TRANSLATION",
                status="PENDING",
                current_step="INITIALIZING",
                progress_percent=0.0,
            )
            sess.add(run)
            await sess.commit()
            await sess.refresh(run)
        return run

    async def _update_run_status(
        self,
        sess: AsyncSession,
        exam_id: int,
        status: str,
        current_step: str,
        progress_percent: float,
        error_log: Optional[str] = None,
    ) -> PipelineRun:
        run = await self._get_or_create_pipeline_run(sess, exam_id)
        step_before_update = run.current_step
        run.status = status
        run.current_step = current_step
        run.progress_percent = max(0.0, min(100.0, progress_percent))
        if error_log:
            run.error_log = error_log
        if status in ("COMPLETED", "FAILED", "CANCELLED"):
            run.completed_at = datetime.now(timezone.utc)

        sess.add(run)
        await sess.commit()
        await sess.refresh(run)
        await invalidate_pipeline_status_cache()

        if status == "FAILED":
            from app.services.pipeline_alert_service import notify_pipeline_failure
            await notify_pipeline_failure(
                exam_id, "QUESTION_TRANSLATION", error_log, failed_step=f"{step_before_update} → {current_step}"
            )
        return run

    async def translate_exam(
        self,
        exam_id: int,
        target_languages: Optional[List[str]] = None,
        task_id: Optional[str] = None,
        force_retranslate: bool = False,
        include_explanations: bool = True,
        include_questions: bool = True,
    ) -> Dict[str, Any]:
        """
        Translates all questions, options, and passages for the specified exam
        into the given languages, limited to the active translation languages
        (TRANSLATION_LANGUAGES; default English, Hindi, Marathi), which are also the default.
        Idempotent: skips any translations already present in the database.
        """
        log = TaskLoggerAdapter(logger, task_id=task_id or str(exam_id))
        if not getattr(self.settings, "ENABLE_TRANSLATION_PIPELINE", False):
            log.info(f"🚫 Translation pipeline is disabled. Skipping translate_exam for Exam #{exam_id}.")
            return {"status": "DISABLED", "message": "Translation pipeline is disabled.", "exam_id": exam_id}

        log.info(f"🌐 [TRANSLATION PIPELINE STARTED] Exam ID: {exam_id}")

        async def _execute(sess: AsyncSession) -> Dict[str, Any]:
            exam = await sess.get(Exam, exam_id)
            if not exam:
                raise ValueError(f"Exam #{exam_id} not found in database.")

            await self._update_run_status(
                sess, exam_id, "RUNNING", "SCANNING_QUESTIONS", 5.0
            )

            # Determine target languages to translate
            # Only active languages are ever translated, whatever the caller asks for, so no
            # Gemini credits go to a language the platform does not offer
            active = [(l.code, l.enum_name) for l in get_active_translation_languages()]
            if target_languages:
                requested = {normalize_language(l)[0] for l in target_languages if is_active_translation_language(l)}
                langs_to_process = [pair for pair in active if pair[0] in requested]
            else:
                langs_to_process = active

            # 1. Fetch questions for this exam
            q_stmt = (
                select(Question)
                # Rejected questions are never shown, so they are not translated (no credits spent on them)
                .where(Question.exam_id == exam_id, col(Question.status) != QuestionStatus.REJECTED)
                .order_by(col(Question.question_number_in_paper))
            )
            q_res = await sess.exec(q_stmt)
            questions = q_res.all()

            if not questions:
                log.warning(f"No questions found for Exam #{exam_id}.")
                await self._update_run_status(
                    sess, exam_id, "COMPLETED", "NO_QUESTIONS_TO_TRANSLATE", 100.0
                )
                return {
                    "exam_id": exam_id,
                    "status": "COMPLETED",
                    "questions_count": 0,
                    "translations_added": 0,
                }

            q_ids = [q.id for q in questions]

            # 2. Fetch options for these questions
            opts_stmt = (
                select(QuestionOption)
                .where(col(QuestionOption.question_id).in_(q_ids))
                .order_by(col(QuestionOption.display_order))
            )
            opts_res = await sess.exec(opts_stmt)
            options = opts_res.all()
            opt_ids = [o.id for o in options]

            # 3. Fetch passages for this exam
            pass_stmt = select(Passage).where(Passage.exam_id == exam_id)
            pass_res = await sess.exec(pass_stmt)
            passages = pass_res.all()
            pass_ids = [p.id for p in passages]

            # 4. Fetch existing translations to prevent duplicate work
            existing_q_trans_stmt = select(QuestionTranslation).where(
                col(QuestionTranslation.question_id).in_(q_ids)
            )
            existing_q_trans = (await sess.exec(existing_q_trans_stmt)).all()
            q_trans_set: Set[Tuple[int, str]] = {
                (t.question_id, t.language.value if hasattr(t.language, "value") else str(t.language))
                for t in existing_q_trans
            }

            # Map English question stems as base text
            q_eng_text: Dict[int, str] = {}
            for t in existing_q_trans:
                lang_str = t.language.value if hasattr(t.language, "value") else str(t.language)
                if lang_str == "ENGLISH":
                    q_eng_text[t.question_id] = t.question_text
            for q in questions:
                if q.id not in q_eng_text:
                    # Fallback to any existing translation or generic stem
                    match = next((t for t in existing_q_trans if t.question_id == q.id), None)
                    q_eng_text[q.id] = match.question_text if match else f"Question #{q.question_number_in_paper}"

            existing_opt_trans_stmt = select(OptionTranslation).where(
                col(OptionTranslation.option_id).in_(opt_ids)
            )
            existing_opt_trans = (await sess.exec(existing_opt_trans_stmt)).all()
            opt_trans_set: Set[Tuple[int, str]] = {
                (ot.option_id, ot.language.value if hasattr(ot.language, "value") else str(ot.language))
                for ot in existing_opt_trans
            }

            opt_eng_text: Dict[int, str] = {}
            for ot in existing_opt_trans:
                lang_str = ot.language.value if hasattr(ot.language, "value") else str(ot.language)
                if lang_str == "ENGLISH":
                    opt_eng_text[ot.option_id] = ot.option_text
            for opt in options:
                if opt.id not in opt_eng_text:
                    match = next((ot for ot in existing_opt_trans if ot.option_id == opt.id), None)
                    opt_eng_text[opt.id] = match.option_text if match else f"Option {opt.option_label}"

            existing_pass_trans_stmt = select(PassageTranslation).where(
                col(PassageTranslation.passage_id).in_(pass_ids)
            )
            existing_pass_trans = (await sess.exec(existing_pass_trans_stmt)).all()
            pass_trans_set: Set[Tuple[int, str]] = {
                (pt.passage_id, pt.language.value if hasattr(pt.language, "value") else str(pt.language))
                for pt in existing_pass_trans
            }

            # A Hindi/Marathi row that is the English unchanged (a failed translation saved as a copy) is
            # translated again and overwritten: the tracker counts it as untranslated too
            from app.services.translation_coverage_service import is_english_copy
            q_copies: Dict[Tuple[int, str], QuestionTranslation] = {}
            for t in existing_q_trans:
                key = (t.question_id, t.language.value if hasattr(t.language, "value") else str(t.language))
                if key[1] != "ENGLISH" and is_english_copy(t.question_text, q_eng_text.get(t.question_id)):
                    q_copies[key] = t
                    q_trans_set.discard(key)
            opt_copies: Dict[Tuple[int, str], OptionTranslation] = {}
            for ot in existing_opt_trans:
                key = (ot.option_id, ot.language.value if hasattr(ot.language, "value") else str(ot.language))
                if key[1] != "ENGLISH" and is_english_copy(ot.option_text, opt_eng_text.get(ot.option_id)):
                    opt_copies[key] = ot
                    opt_trans_set.discard(key)

            pass_eng_text: Dict[int, str] = {}
            for pt in existing_pass_trans:
                lang_str = pt.language.value if hasattr(pt.language, "value") else str(pt.language)
                if lang_str == "ENGLISH":
                    pass_eng_text[pt.passage_id] = pt.passage_text

            total_added = 0
            total_langs = len(langs_to_process)

            # 5. Process each target language
            for lang_idx, (target_iso, target_enum) in enumerate(langs_to_process if include_questions else [], 1):
                pct = 5.0 + (90.0 * (lang_idx - 1) / total_langs)
                step_name = f"TRANSLATING_{target_enum} ({lang_idx}/{total_langs})"
                await self._update_run_status(sess, exam_id, "RUNNING", step_name, pct)
                log.info(f"🔄 [{lang_idx}/{total_langs}] Translating Exam #{exam_id} into {target_enum} ({target_iso})...")

                # Resolve Enum member or string
                try:
                    lang_db_enum = LanguageCode[target_enum]
                except (KeyError, AttributeError):
                    lang_db_enum = target_enum

                # Check missing question stems, options, and passages
                missing_qs = [q for q in questions if force_retranslate or (q.id, target_enum) not in q_trans_set]
                missing_opts = [o for o in options if force_retranslate or (o.id, target_enum) not in opt_trans_set]
                missing_passes = [p for p in passages if (force_retranslate or (p.id, target_enum) not in pass_trans_set) and p.id in pass_eng_text]

                all_raw_texts = (
                    [q_eng_text.get(q.id, "") for q in missing_qs]
                    + [opt_eng_text.get(o.id, "") for o in missing_opts]
                    + [pass_eng_text.get(p.id, "") for p in missing_passes]
                )
                unique_texts = list(dict.fromkeys(t for t in all_raw_texts if t and str(t).strip()))
                trans_dict = {}
                failed: Set[str] = set()
                if unique_texts:
                    translated_list = await self.translator.translate_batch(
                        unique_texts, target_language=target_iso, source_language="en"
                    )
                    trans_dict = dict(zip(unique_texts, translated_list))
                    # Texts the translator reports as failed are not saved, so the next run retries
                    # them instead of storing the English as the translation
                    reported = getattr(self.translator, "failed_texts", None)
                    failed = set(reported) if isinstance(reported, (set, frozenset, list, tuple)) else set()
                    if failed:
                        log.warning(f"{len(failed)} {target_enum} text(s) for Exam #{exam_id} failed to translate; left for retry.")
                missing_qs = [q for q in missing_qs if q_eng_text.get(q.id, "") not in failed]
                missing_opts = [o for o in missing_opts if opt_eng_text.get(o.id, "") not in failed]
                missing_passes = [p for p in missing_passes if pass_eng_text.get(p.id, "") not in failed]

                to_insert_qt = []
                for q in missing_qs:
                    orig_text = q_eng_text.get(q.id, "")
                    t_text = trans_dict.get(orig_text, orig_text)
                    copy_row = q_copies.get((q.id, target_enum))
                    if copy_row is not None and not force_retranslate:
                        copy_row.question_text = t_text
                        sess.add(copy_row)
                        q_trans_set.add((q.id, target_enum))
                        total_added += 1
                        continue
                    to_insert_qt.append(QuestionTranslation(
                        question_id=q.id,
                        language=lang_db_enum,
                        question_text=t_text,
                    ))
                    q_trans_set.add((q.id, target_enum))
                    total_added += 1

                to_insert_ot = []
                for o in missing_opts:
                    orig_text = opt_eng_text.get(o.id, "")
                    t_text = trans_dict.get(orig_text, orig_text)
                    copy_row = opt_copies.get((o.id, target_enum))
                    if copy_row is not None and not force_retranslate:
                        copy_row.option_text = t_text
                        sess.add(copy_row)
                        opt_trans_set.add((o.id, target_enum))
                        total_added += 1
                        continue
                    to_insert_ot.append(OptionTranslation(
                        option_id=o.id,
                        language=lang_db_enum,
                        option_text=t_text,
                    ))
                    opt_trans_set.add((o.id, target_enum))
                    total_added += 1

                to_insert_pt = []
                for p in missing_passes:
                    orig_text = pass_eng_text.get(p.id, "")
                    t_text = trans_dict.get(orig_text, orig_text)
                    to_insert_pt.append(PassageTranslation(
                        passage_id=p.id,
                        language=lang_db_enum,
                        passage_text=t_text,
                    ))
                    pass_trans_set.add((p.id, target_enum))
                    total_added += 1

                if force_retranslate:
                    for qt in to_insert_qt:
                        existing = next((t for t in existing_q_trans if t.question_id == qt.question_id and (t.language.value if hasattr(t.language, "value") else str(t.language)) == target_enum), None)
                        if existing:
                            existing.question_text = qt.question_text
                            sess.add(existing)
                    for ot in to_insert_ot:
                        existing_o = next((t for t in existing_opt_trans if t.option_id == ot.option_id and (t.language.value if hasattr(t.language, "value") else str(t.language)) == target_enum), None)
                        if existing_o:
                            existing_o.option_text = ot.option_text
                            sess.add(existing_o)
                else:
                    from app.db.upsert import bulk_insert_on_conflict_do_nothing
                    if to_insert_qt:
                        await bulk_insert_on_conflict_do_nothing(
                            sess, QuestionTranslation, to_insert_qt, ["question_id", "language"]
                        )
                    if to_insert_ot:
                        await bulk_insert_on_conflict_do_nothing(
                            sess, OptionTranslation, to_insert_ot, ["option_id", "language"]
                        )
                    if to_insert_pt:
                        await bulk_insert_on_conflict_do_nothing(
                            sess, PassageTranslation, to_insert_pt, ["passage_id", "language"]
                        )

                # Commit batch for this language safely with retries
                await sess.commit()

            # 6. Explanations and option analyses (English -> Hindi/Marathi). A failure here doesn't
            # undo the question translations; the next translation run retries what's missing.
            explanation_counts: Dict[str, int] = {}
            try:
                if not include_explanations:
                    raise _SkipExplanations()
                await self._update_run_status(sess, exam_id, "RUNNING", "TRANSLATING_EXPLANATIONS", 96.0)
                from app.services.explanation_translation_service import translate_explanations
                explanation_counts = await translate_explanations(
                    sess, self.translator, question_ids=q_ids,
                    target_languages=[iso for iso, _ in langs_to_process],
                )
            except _SkipExplanations:
                pass
            except TranslationAborted:
                raise
            except Exception as expl_err:
                await sess.rollback()
                log.warning(f"Explanation translation for Exam #{exam_id} failed (left for the next run): {expl_err}")

            # 7. Finalize PipelineRun
            await self._update_run_status(
                sess, exam_id, "COMPLETED", "ALL_LANGUAGES_TRANSLATED", 100.0
            )
            await invalidate_exam_cache(str(exam_id))

            log.info(f"✅ [TRANSLATION PIPELINE COMPLETE] Exam #{exam_id}: {total_added} translations added across {total_langs} languages.")
            added_expl = explanation_counts.get("explanations_added", 0) + explanation_counts.get("analyses_added", 0)
            if total_added or added_expl:  # a run checks every paper it covers: only real work is logged
                from app.services import exam_activity_service as activity
                await activity.record(
                    "TRANSLATION_COMPLETED", stage="translation", status=activity.SUCCESS, exam=exam,
                    message=(f"Translation finished: {total_added} question/option/passage text(s) and "
                             f"{added_expl} explanation/analysis text(s) added "
                             f"({', '.join(iso for iso, _ in langs_to_process if iso != 'en')})."),
                    details={"translations_added": total_added, "languages": [iso for iso, _ in langs_to_process],
                             "explanations_added": explanation_counts.get("explanations_added", 0),
                             "analyses_added": explanation_counts.get("analyses_added", 0),
                             "questions": len(questions), "task_id": task_id},
                    session=sess,
                )
            return {
                "success": True,
                "exam_id": exam_id,
                "status": "COMPLETED",
                "questions_count": len(questions),
                "translations_added": total_added,
                "languages_processed": total_langs,
                "explanations_added": explanation_counts.get("explanations_added", 0),
                "analyses_added": explanation_counts.get("analyses_added", 0),
            }

        try:
            with llm_usage_scope(exam_id=exam_id):
                if self.session is not None:
                    return await _execute(self.session)
                else:
                    async with managed_async_session() as sess:
                        return await _execute(sess)
        except TranslationAborted as stop:
            # Out of credit, bad key, the admin's Stop button or the run's budget: everything saved is
            # kept and the paper is left as it is for the next run
            log.warning(f"⏹️ [TRANSLATION STOPPED] Exam #{exam_id}: {stop.message}")
            try:
                async with managed_async_session() as err_sess:
                    await self._update_run_status(
                        err_sess, exam_id, "CANCELLED" if stop.code in ("stopped", "budget") else "FAILED",
                        f"STOPPED_{stop.code.upper()}", 0.0, error_log=stop.message,
                    )
            except Exception:
                pass
            raise
        except Exception as e:
            log.error(f"❌ [TRANSLATION PIPELINE FAILED] Exam #{exam_id}: {e}", exc_info=True)
            try:
                if self.session is not None:
                    await self._update_run_status(
                        self.session, exam_id, "FAILED", "TRANSLATION_ERROR", 0.0, error_log=str(e)
                    )
                else:
                    async with managed_async_session() as err_sess:
                        await self._update_run_status(
                            err_sess, exam_id, "FAILED", "TRANSLATION_ERROR", 0.0, error_log=str(e)
                        )
            except Exception:
                pass
            # Written in a session of its own (after the run's status), never in the failed one
            from app.services import exam_activity_service as activity
            await activity.record(
                "TRANSLATION_FAILED", stage="translation", status=activity.FAILED, exam_id=exam_id,
                message=f"Translation failed: {str(e)[:400]} Saved translations are kept; the next translation run retries the rest.",
                details={"error": f"{type(e).__name__}: {str(e)[:1500]}", "task_id": task_id},
            )
            raise e


class _SkipExplanations(Exception):
    """Internal: the run asked for question texts only."""
