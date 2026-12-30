import asyncio
from datetime import datetime, timedelta, timezone
from typing import Optional, Dict, Any, List
from fastapi import HTTPException
from fastapi.responses import Response
from sqlmodel import select, col, func
from sqlmodel.ext.asyncio.session import AsyncSession

from app.engine.report_compiler import compile_comprehensive_psychometric_report
from app.formatters.report_json_formatter import format_report_to_json
from app.formatters.report_yaml_formatter import format_report_to_yaml
from app.formatters.report_markdown_formatter import format_report_to_markdown
from app.db.models import (
    User,
    Exam,
    ExamAttempt,
    AttemptStatus,
    UserSkillProfile,
    UserTaxonomyMastery,
    ExamQuestionReport,
    ExamAttemptReport,
    UserSkillProgressionReport,
    Question,
)
from app.config.logger import setup_logger
logger = setup_logger("AnalyticsService")

# Track attempts that have been auto-retriggered in this worker to prevent concurrent duplicate pipelines
_RETRIGGERED_ATTEMPTS = set()


STANDARD_SUBJECTS = ['History', 'Polity', 'Geography', 'Economy', 'Science & Tech', 'Environment', 'CSAT']
# Fewest answers a subject needs before its platform-wide accuracy is shown as a benchmark
PLATFORM_MIN_ANSWERS = 20


# UPSC GS Paper 1: score out of 200 -> percentile, interpolated between historical cut-off brackets
UPSC_SCORE_PERCENTILE_BRACKETS = [
    (0.0, 0.0),
    (60.0, 40.0),
    (80.0, 75.0),
    (95.0, 95.0),
    (110.0, 99.0),
    (200.0, 99.99),
]


def _upsc_percentile(score_out_of_200: float) -> float:
    brackets = UPSC_SCORE_PERCENTILE_BRACKETS
    if score_out_of_200 <= brackets[0][0]:
        return brackets[0][1]
    if score_out_of_200 >= brackets[-1][0]:
        return brackets[-1][1]
    for (s_low, p_low), (s_high, p_high) in zip(brackets, brackets[1:]):
        if s_low <= score_out_of_200 <= s_high:
            ratio = (score_out_of_200 - s_low) / (s_high - s_low) if s_high > s_low else 0
            return round(p_low + ratio * (p_high - p_low), 2)
    return 0.0


def _readiness_index(
    accuracy: Optional[float], answered: int, attempts: int, icrs: Optional[float]
) -> Optional[int]:
    """0-100 readiness: 35% accuracy, 25% volume (100 answers = full), 20% tests (5 = full), 20% ICRS.

    None when nothing has been answered. Without an ICRS profile the other three are re-weighted to 100%.
    """
    if accuracy is None or answered <= 0:
        return None
    parts = [
        (0.35, accuracy),
        (0.25, min(answered / 100.0, 1.0) * 100),
        (0.20, min(attempts / 5.0, 1.0) * 100),
    ]
    if icrs is not None:
        parts.append((0.20, icrs))
    weight = sum(w for w, _ in parts)
    return max(0, min(100, int(round(sum(w * v for w, v in parts) / weight))))


def _bucket_subject(stats: Dict[str, Dict[str, Any]], resolved_subject: str) -> str:
    """Stats key for a resolved subject name: one of the standard subjects when it matches, else its own bucket."""
    sub_key = resolved_subject.lower().strip()
    for std in STANDARD_SUBJECTS:
        std_k = std.lower()
        if std_k in sub_key or sub_key in std_k or ('science' in std_k and 'science' in sub_key):
            stats.setdefault(std_k, {'subject': std, 'total_attempted': 0, 'total_correct': 0})
            return std_k
    formatted_name = resolved_subject.replace('_', ' ').replace('-', ' ').title()
    key = formatted_name.lower()
    stats.setdefault(key, {'subject': formatted_name, 'total_attempted': 0, 'total_correct': 0})
    return key


class AnalyticsService:
    """Service compiling and formatting psychometric diagnostic analytics reports."""

    def __init__(self, session: AsyncSession):
        self.session = session

    async def _with_question_tags(self, report: Dict[str, Any]) -> Dict[str, Any]:
        """Copy of the report whose per-question items also carry the paper's Nature, Approach and
        Core Concept tags (question_nature, question_approach, core_concept_tag).

        Read from the questions table at serve time, so reports computed before the tags existed get
        them too. Items whose question has no tags are left as they are. The stored report is not changed.
        """
        items = report.get("part_1_per_question_analysis") if isinstance(report, dict) else None
        if not items or not isinstance(items, list):
            return report
        ids = set()
        for it in items:
            try:
                ids.add(int(it.get("question_id")))
            except (TypeError, ValueError, AttributeError):
                continue
        if not ids:
            return report
        try:
            rows = (await self.session.exec(
                select(Question.id, Question.nature_raw, Question.approach_raw, Question.core_concept_raw)
                .where(col(Question.id).in_(ids))
            )).all()
        except Exception as exc:
            logger.warning(f"Could not load question tags for report: {exc}")
            return report
        tags = {str(qid): (nat, app, core) for qid, nat, app, core in rows if nat or app or core}
        if not tags:
            return report
        out_items = []
        for it in items:
            t = tags.get(str(it.get("question_id"))) if isinstance(it, dict) else None
            if t:
                it = {**it, "question_nature": t[0], "question_approach": t[1], "core_concept_tag": t[2]}
            out_items.append(it)
        return {**report, "part_1_per_question_analysis": out_items}

    async def get_psychometric_report_json(
        self,
        user_id: Optional[int] = None,
        exam_id: Optional[int] = None,
        attempt_id: Optional[int] = None,
    ) -> Response:
        try:
            if attempt_id:
                rep_stmt = select(ExamAttemptReport).where(ExamAttemptReport.attempt_id == attempt_id)
                rep_db = (await self.session.exec(rep_stmt)).first()
                if rep_db and rep_db.full_report_json:
                    json_content = format_report_to_json(await self._with_question_tags(rep_db.full_report_json))
                    return Response(content=json_content, media_type="application/json")

                attempt = await self.session.get(ExamAttempt, attempt_id)
                if attempt and attempt.report_metadata_json and isinstance(attempt.report_metadata_json, dict):
                    json_content = format_report_to_json(await self._with_question_tags(attempt.report_metadata_json))
                    return Response(content=json_content, media_type="application/json")

                if attempt and attempt.status == AttemptStatus.SUBMITTED:
                    for _ in range(5):
                        await asyncio.sleep(1.0)
                        rep_db = (await self.session.exec(rep_stmt)).first()
                        if rep_db and rep_db.full_report_json:
                            json_content = format_report_to_json(await self._with_question_tags(rep_db.full_report_json))
                            return Response(content=json_content, media_type="application/json")
                        await self.session.refresh(attempt)
                        if attempt.report_metadata_json and isinstance(attempt.report_metadata_json, dict):
                            json_content = format_report_to_json(await self._with_question_tags(attempt.report_metadata_json))
                            return Response(content=json_content, media_type="application/json")

            report_data = await compile_comprehensive_psychometric_report(
                self.session, user_id=user_id, exam_id=exam_id, attempt_id=attempt_id
            )
            json_content = format_report_to_json(await self._with_question_tags(report_data))
            return Response(content=json_content, media_type="application/json")
        except ValueError as val_err:
            raise HTTPException(status_code=404, detail=str(val_err))
        except HTTPException:
            raise
        except Exception as exc:
            logger.error(
                f"Error compiling JSON report for Attempt '{attempt_id or exam_id}': {exc}",
                exc_info=True,
            )
            raise HTTPException(status_code=500, detail=str(exc))

    async def get_psychometric_report_yaml(
        self,
        user_id: Optional[int] = None,
        exam_id: Optional[int] = None,
        attempt_id: Optional[int] = None,
    ) -> Response:
        try:
            if attempt_id:
                rep_stmt = select(ExamAttemptReport).where(ExamAttemptReport.attempt_id == attempt_id)
                rep_db = (await self.session.exec(rep_stmt)).first()
                if rep_db and rep_db.full_report_json:
                    yaml_content = format_report_to_yaml(rep_db.full_report_json)
                    return Response(content=yaml_content, media_type="text/yaml")

                attempt = await self.session.get(ExamAttempt, attempt_id)
                if attempt and attempt.report_metadata_json and isinstance(attempt.report_metadata_json, dict):
                    yaml_content = format_report_to_yaml(attempt.report_metadata_json)
                    return Response(content=yaml_content, media_type="text/yaml")

                if attempt and attempt.status == AttemptStatus.SUBMITTED:
                    for _ in range(5):
                        await asyncio.sleep(1.0)
                        rep_db = (await self.session.exec(rep_stmt)).first()
                        if rep_db and rep_db.full_report_json:
                            yaml_content = format_report_to_yaml(rep_db.full_report_json)
                            return Response(content=yaml_content, media_type="text/yaml")
                        await self.session.refresh(attempt)
                        if attempt.report_metadata_json and isinstance(attempt.report_metadata_json, dict):
                            yaml_content = format_report_to_yaml(attempt.report_metadata_json)
                            return Response(content=yaml_content, media_type="text/yaml")

            report_data = await compile_comprehensive_psychometric_report(
                self.session, user_id=user_id, exam_id=exam_id, attempt_id=attempt_id
            )
            yaml_content = format_report_to_yaml(report_data)
            return Response(content=yaml_content, media_type="text/yaml")
        except ValueError as val_err:
            raise HTTPException(status_code=404, detail=str(val_err))
        except HTTPException:
            raise
        except Exception as exc:
            logger.error(
                f"Error compiling YAML report for Attempt '{attempt_id or exam_id}': {exc}",
                exc_info=True,
            )
            raise HTTPException(status_code=500, detail=str(exc))

    async def get_psychometric_report_markdown(
        self,
        user_id: Optional[int] = None,
        exam_id: Optional[int] = None,
        attempt_id: Optional[int] = None,
    ) -> Response:
        try:
            if attempt_id:
                rep_stmt = select(ExamAttemptReport).where(ExamAttemptReport.attempt_id == attempt_id)
                rep_db = (await self.session.exec(rep_stmt)).first()
                if rep_db and rep_db.full_report_json:
                    markdown_content = format_report_to_markdown(rep_db.full_report_json)
                    return Response(content=markdown_content, media_type="text/markdown")

                attempt = await self.session.get(ExamAttempt, attempt_id)
                if attempt and attempt.report_metadata_json and isinstance(attempt.report_metadata_json, dict):
                    markdown_content = format_report_to_markdown(attempt.report_metadata_json)
                    return Response(content=markdown_content, media_type="text/markdown")

                if attempt and attempt.status == AttemptStatus.SUBMITTED:
                    for _ in range(5):
                        await asyncio.sleep(1.0)
                        rep_db = (await self.session.exec(rep_stmt)).first()
                        if rep_db and rep_db.full_report_json:
                            markdown_content = format_report_to_markdown(rep_db.full_report_json)
                            return Response(content=markdown_content, media_type="text/markdown")
                        await self.session.refresh(attempt)
                        if attempt.report_metadata_json and isinstance(attempt.report_metadata_json, dict):
                            markdown_content = format_report_to_markdown(attempt.report_metadata_json)
                            return Response(content=markdown_content, media_type="text/markdown")

            report_data = await compile_comprehensive_psychometric_report(
                self.session, user_id=user_id, exam_id=exam_id, attempt_id=attempt_id
            )
            markdown_content = format_report_to_markdown(report_data)
            return Response(content=markdown_content, media_type="text/markdown")
        except ValueError as val_err:
            raise HTTPException(status_code=404, detail=str(val_err))
        except HTTPException:
            raise
        except Exception as exc:
            logger.error(
                f"Error compiling Markdown report for Attempt '{attempt_id or exam_id}': {exc}",
                exc_info=True,
            )
            raise HTTPException(status_code=500, detail=str(exc))

    async def get_attempt_report_pdf(self, attempt_id: int) -> tuple[bytes, str]:
        """The attempt's report as a PDF, and the exam's name for the file. Uses the report the analytics page shows."""
        import json
        from app.formatters.report_pdf_formatter import format_report_to_pdf
        from app.services.scoring import question_marks

        not_ready = HTTPException(status_code=409, detail="Your report isn't ready yet. Please try again in a moment.")
        attempt = await self.session.get(ExamAttempt, attempt_id)
        # Never for a test still being taken: the PDF lists the correct answers
        if not attempt or attempt.status not in (AttemptStatus.SUBMITTED, AttemptStatus.EVALUATED):
            raise not_ready
        exam_id, user_id, taken_on = attempt.exam_id, attempt.user_id, attempt.submitted_at or attempt.started_at
        report = json.loads((await self.get_psychometric_report_json(attempt_id=attempt_id)).body or b"{}")
        ids = {int(q["question_id"]) for q in report.get("part_1_per_question_analysis") or [] if str(q.get("question_id")).isdigit()}
        rows = (await self.session.exec(
            select(Question.id, Question.marks, Question.negative_marks).where(col(Question.id).in_(ids))
        )).all()
        exam = await self.session.get(Exam, exam_id)
        user = await self.session.get(User, user_id)
        name = exam.name if exam else "Test"
        if taken_on:
            taken_on = (taken_on if taken_on.tzinfo else taken_on.replace(tzinfo=timezone.utc)).astimezone(timezone(timedelta(hours=5, minutes=30)))
        try:
            # Drawing a long paper takes a moment; keep other requests moving
            pdf = await asyncio.to_thread(
                format_report_to_pdf, report, name, (user.full_name if user else "") or "", taken_on,
                {qid: question_marks(pos, neg) for qid, pos, neg in rows},
            )
        except ValueError:
            raise not_ready
        return pdf, name

    async def get_attempt_question_report(
        self,
        attempt_id: int,
        page: Optional[int] = None,
        page_size: Optional[int] = None,
    ) -> Dict[str, Any]:
        """Fetches Report 1: Question-Level Detailed Diagnostic & Explanation Report with optional pagination."""
        from app.cache import get_cache, build_cache_key
        cache = get_cache()
        cache_key = build_cache_key("analytics:attempt_q", str(attempt_id))
        cached_data = await cache.get(cache_key)
        
        all_questions = []

        if cached_data is not None and isinstance(cached_data, dict) and "questions" in cached_data:
            all_questions = cached_data["questions"]
        else:
            attempt = await self.session.get(ExamAttempt, attempt_id)
            if not attempt:
                raise HTTPException(status_code=404, detail="Attempt not found.")

            # 1. Instant DB Cache from attempt.report_metadata_json (contains full per-question analysis & explanations)
            if attempt.report_metadata_json and isinstance(attempt.report_metadata_json, dict):
                part_1 = attempt.report_metadata_json.get("part_1_per_question_analysis")
                if part_1 and len(part_1) > 0:
                    all_questions = part_1
                    await cache.set(cache_key, {"attempt_id": str(attempt_id), "total_questions": len(part_1), "questions": part_1}, ttl_seconds=5)

            # 2. Database ExamQuestionReport Rows
            if not all_questions:
                stmt = (
                    select(ExamQuestionReport)
                    .where(ExamQuestionReport.attempt_id == attempt_id)
                    .order_by(col(ExamQuestionReport.question_number).asc())
                )
                res = await self.session.exec(stmt)
                rows = res.all()
                if rows:
                    all_questions = [
                        {
                            "question_number": r.question_number,
                            "question_id": str(r.question_id),
                            "is_correct": r.is_correct,
                            "final_score": r.final_score,
                            "time_taken_seconds": r.time_taken_seconds,
                            "expected_time_seconds": r.expected_time_seconds,
                            "time_window": r.time_window,
                            "closeness_score": r.closeness_score,
                            "closeness_classification": r.closeness_classification,
                            "gti_item_score": r.gti_item_score,
                            "is_option_switched": r.is_option_switched,
                            "blooms_level": r.blooms_level,
                            "explanation": r.explanation_json,
                        }
                        for r in rows
                    ]
                    await cache.set(cache_key, {"attempt_id": str(attempt_id), "total_questions": len(all_questions), "questions": all_questions}, ttl_seconds=5)

            # 3. Synchronously evaluate report
            if not all_questions:
                rep = await compile_comprehensive_psychometric_report(self.session, attempt_id=attempt_id)
                if rep and rep.get("part_1_per_question_analysis"):
                    all_questions = rep["part_1_per_question_analysis"]
                    await cache.set(cache_key, {"attempt_id": str(attempt_id), "total_questions": len(all_questions), "questions": all_questions}, ttl_seconds=5)

        if not all_questions:
            raise HTTPException(status_code=404, detail="Question-level diagnostic report not available.")

        total_q = len(all_questions)

        if page is not None and page >= 1:
            p_size = page_size if page_size and page_size >= 1 else 10
            import math
            total_pages = max(1, math.ceil(total_q / p_size))
            start_idx = (page - 1) * p_size
            end_idx = start_idx + p_size
            paged_questions = all_questions[start_idx:end_idx]
            return {
                "attempt_id": str(attempt_id),
                "total_questions": total_q,
                "page": page,
                "page_size": p_size,
                "total_pages": total_pages,
                "questions": paged_questions,
            }

        return {
            "attempt_id": str(attempt_id),
            "total_questions": total_q,
            "questions": all_questions,
        }

    async def get_attempt_exam_report(self, attempt_id: int) -> Dict[str, Any]:
        """Fetches Report 2: Exam-Level 12-Matrix Aggregated Performance Report."""
        from app.cache import get_cache, build_cache_key
        cache = get_cache()
        cache_key = build_cache_key("analytics:attempt_exam", str(attempt_id))
        cached_data = await cache.get(cache_key)
        if cached_data is not None:
            return cached_data

        stmt = select(ExamAttemptReport).where(ExamAttemptReport.attempt_id == attempt_id)
        res = await self.session.exec(stmt)
        rep_db = res.first()
        if rep_db:
            res_data = {
                "attempt_id": str(attempt_id),
                "user_id": str(rep_db.user_id),
                "exam_id": str(rep_db.exam_id),
                "matrices_summary": rep_db.matrices_summary_json,
                "taxonomy_breakdown": rep_db.taxonomy_breakdown_json,
                "llm_insight": rep_db.llm_insight_json,
                "created_at": rep_db.created_at.isoformat() if rep_db.created_at else None,
            }
            await cache.set(cache_key, res_data, ttl_seconds=5)
            return res_data

        # 2. Instant DB Cache: attempt.report_metadata_json
        attempt = await self.session.get(ExamAttempt, attempt_id)
        if attempt and attempt.report_metadata_json and isinstance(attempt.report_metadata_json, dict):
            meta = attempt.report_metadata_json
            ai_insight = (
                meta.get("llm_insight")
                or meta.get("ai_cognitive_insights")
                or meta.get("part_3_aggregated_user_report", {}).get("llm_insight")
                or meta.get("part_3_aggregated_user_report", {}).get("mentorship_insight")
                or meta.get("part_2_exam_macro_scorecard", {}).get("mentorship_insight")
                or meta.get("part_2_exam_macro_scorecard", {}).get("ai_cognitive_insights")
            )
            res_data = {
                "attempt_id": str(attempt_id),
                "matrices_summary": meta.get("part_3_aggregated_user_report", {}) or meta.get("part_2_exam_macro_scorecard", {}),
                "taxonomy_breakdown": meta.get("part_2_taxonomy_analysis", {}) or meta.get("part_3_taxonomy_hierarchy_retention", {}),
                "llm_insight": ai_insight,
                "metadata": meta.get("metadata", {}),
            }
            await cache.set(cache_key, res_data, ttl_seconds=5)
            return res_data

        # 3. Fallback to compiled report
        full_rep = await compile_comprehensive_psychometric_report(self.session, attempt_id=attempt_id)
        if attempt and not attempt.report_metadata_json:
            attempt.report_metadata_json = full_rep
            self.session.add(attempt)
            await self.session.commit()

        ai_insight_compiled = (
            full_rep.get("llm_insight")
            or full_rep.get("ai_cognitive_insights")
            or full_rep.get("part_3_aggregated_user_report", {}).get("llm_insight")
            or full_rep.get("part_3_aggregated_user_report", {}).get("mentorship_insight")
            or full_rep.get("part_2_exam_macro_scorecard", {}).get("mentorship_insight")
            or full_rep.get("part_2_exam_macro_scorecard", {}).get("ai_cognitive_insights")
        )
        res_data = {
            "attempt_id": str(attempt_id),
            "matrices_summary": full_rep.get("part_3_aggregated_user_report", {}) or full_rep.get("part_2_exam_macro_scorecard", {}),
            "taxonomy_breakdown": full_rep.get("part_2_taxonomy_analysis", {}) or full_rep.get("part_3_taxonomy_hierarchy_retention", {}),
            "llm_insight": ai_insight_compiled,
            "metadata": full_rep.get("metadata", {}),
        }
        await cache.set(cache_key, res_data, ttl_seconds=86400)
        return res_data

    async def get_attempt_user_progression_report(self, attempt_id: int) -> Dict[str, Any]:
        """Fetches Report 3: Cumulative User Skill Progression Delta Report."""
        from app.cache import get_cache, build_cache_key
        cache = get_cache()
        cache_key = build_cache_key("analytics:attempt_delta", str(attempt_id))
        cached_data = await cache.get(cache_key)
        if cached_data is not None:
            return cached_data

        stmt = select(UserSkillProgressionReport).where(UserSkillProgressionReport.attempt_id == attempt_id)
        res = await self.session.exec(stmt)
        prog_db = res.first()
        if prog_db:
            res_data = {
                "attempt_id": str(attempt_id),
                "user_id": str(prog_db.user_id),
                "previous_metrics": prog_db.previous_metrics_json,
                "updated_metrics": prog_db.updated_metrics_json,
                "deltas": prog_db.deltas_json,
                "taxonomy_promotions": prog_db.taxonomy_promotions_json,
                "spaced_repetition_schedule": prog_db.spaced_repetition_schedule_json,
                "created_at": prog_db.created_at.isoformat() if prog_db.created_at else None,
            }
            await cache.set(cache_key, res_data, ttl_seconds=5)
            return res_data

        # Synchronously evaluate report to generate true progression delta
        await compile_comprehensive_psychometric_report(self.session, attempt_id=attempt_id)
        prog_stmt_after = select(UserSkillProgressionReport).where(UserSkillProgressionReport.attempt_id == attempt_id)
        prog_db_after = (await self.session.exec(prog_stmt_after)).first()
        if prog_db_after:
            res_data = {
                "attempt_id": str(prog_db_after.attempt_id),
                "user_id": str(prog_db_after.user_id),
                "previous_metrics": prog_db_after.previous_metrics_json,
                "updated_metrics": prog_db_after.updated_metrics_json,
                "deltas": prog_db_after.deltas_json,
                "taxonomy_promotions": prog_db_after.taxonomy_promotions_json,
                "spaced_repetition_schedule": prog_db_after.spaced_repetition_schedule_json,
                "created_at": prog_db_after.created_at.isoformat() if prog_db_after.created_at else None,
            }
            await cache.set(cache_key, res_data, ttl_seconds=5)
            return res_data

        raise HTTPException(status_code=404, detail="User skill progression report not available.")

    async def get_user_skill_profile(self, user_id: int) -> Dict[str, Any]:
        """Fetches the user's cumulative psychometric profile and taxonomy mastery grid."""
        from app.cache import get_cache, build_cache_key
        cache = get_cache()
        cache_key = build_cache_key("analytics:skill_profile", str(user_id))
        cached_data = await cache.get(cache_key)
        if cached_data is not None:
            return cached_data

        prof_res = await self.session.exec(select(UserSkillProfile).where(UserSkillProfile.user_id == user_id))
        profile = prof_res.first()

        tax_res = await self.session.exec(
            select(UserTaxonomyMastery)
            .where(UserTaxonomyMastery.user_id == user_id)
            .order_by(col(UserTaxonomyMastery.updated_at).desc())
        )
        tax_rows = tax_res.all()

        res_data = {
            "user_id": str(user_id),
            "profile": {
                "cumulative_icrs": profile.cumulative_icrs if profile else 65.0,
                "cumulative_irt_theta": profile.cumulative_irt_theta if profile else 0.0,
                "cumulative_gti": profile.cumulative_gti if profile else 0.20,
                "cumulative_oeei": profile.cumulative_oeei if profile else 0.70,
                "cumulative_satoi": profile.cumulative_satoi if profile else 85.0,
                "total_tests_given": profile.total_tests_given if profile else 0,
                "total_questions_answered": profile.total_questions_answered if profile else 0,
            },
            "taxonomy_mastery": [
                {
                    "type": t.taxonomy_type,
                    "name": t.taxonomy_name,
                    "total_attempts": t.total_attempts,
                    "correct_attempts": t.correct_attempts,
                    "mastery_percentage": t.mastery_percentage,
                    "strength_status": t.strength_status,
                }
                for t in tax_rows
                if not any(
                    kw in (t.taxonomy_name or '').lower() or kw in (t.taxonomy_id_code or '').lower()
                    for kw in [
                        "all subjects", "all topics", "all subtopics",
                        "entire exam", "entire subject", "entire topic",
                        "all_subjects", "all_topics", "all_subtopics"
                    ]
                )
            ],
        }
        await cache.set(cache_key, res_data, ttl_seconds=1800)
        return res_data

    async def get_attempt_evaluation_status(self, attempt_id: int) -> Dict[str, Any]:
        """Checks if the psychometric post-submission pipeline evaluation has completed for an attempt."""
        import asyncio
        from datetime import datetime, timezone
        from app.engine.post_submission_pipeline import run_post_submission_pipeline

        attempt = await self.session.get(ExamAttempt, attempt_id)
        if not attempt:
            raise HTTPException(status_code=404, detail="Attempt not found.")

        # Check for explicit failure state
        is_failed = (
            (isinstance(attempt.report_metadata_json, dict) and attempt.report_metadata_json.get("status") == "FAILED")
        )
        if is_failed:
            err_msg = (
                attempt.report_metadata_json.get("error_message") 
                if isinstance(attempt.report_metadata_json, dict) 
                else "Psychometric evaluation failed. Please click Retry."
            )
            return {
                "attempt_id": str(attempt_id),
                "status": "FAILED",
                "is_ready": False,
                "is_failed": True,
                "can_retry": True,
                "progress_percentage": 0,
                "message": err_msg or "Psychometric evaluation encountered an error. Click Retry to recalculate.",
                "submitted_at": attempt.submitted_at.isoformat() if attempt.submitted_at else None,
                "raw_score": attempt.total_score,
                "total_questions": attempt.total_questions,
            }

        if attempt.status == AttemptStatus.IN_PROGRESS:
            return {
                "attempt_id": str(attempt_id),
                "status": "IN_PROGRESS",
                "is_ready": False,
                "is_failed": False,
                "can_retry": False,
                "progress_percentage": 0,
                "message": "Exam is currently in progress. Finish and submit your exam to generate the evaluation report.",
                "submitted_at": None,
                "raw_score": attempt.total_score,
                "total_questions": attempt.total_questions,
            }

        # Check if actual full 12-matrix evaluated report exists or Phase 1 is complete
        has_evaluated_report = False
        if attempt.report_metadata_json and isinstance(attempt.report_metadata_json, dict):
            if attempt.report_metadata_json.get("phase") in ("MATH_COMPLETE", "EVALUATED") or attempt.report_metadata_json.get("is_ready"):
                has_evaluated_report = True
            elif "part_2_exam_macro_scorecard" in attempt.report_metadata_json or "part_3_aggregated_user_report" in attempt.report_metadata_json:
                has_evaluated_report = True

        if not has_evaluated_report:
            rep_stmt = select(ExamAttemptReport).where(ExamAttemptReport.attempt_id == attempt_id)
            rep_db = (await self.session.exec(rep_stmt)).first()
            if rep_db and rep_db.full_report_json is not None:
                has_evaluated_report = True

        is_ready = (attempt.status == AttemptStatus.EVALUATED) or has_evaluated_report

        # Auto-recovery for stuck SUBMITTED attempts
        if not is_ready and attempt.submitted_at:
            time_since = (datetime.now(timezone.utc) - attempt.submitted_at.replace(tzinfo=timezone.utc)).total_seconds()
            if time_since >= 15 and attempt_id not in _RETRIGGERED_ATTEMPTS:
                _RETRIGGERED_ATTEMPTS.add(attempt_id)
                logger.info(f"Attempt {attempt_id} pending in SUBMITTED for {time_since:.1f}s. Auto-triggering pipeline.")
                if attempt.id:
                    asyncio.create_task(run_post_submission_pipeline(attempt.id))

        if attempt.status == AttemptStatus.EVALUATED or (has_evaluated_report and isinstance(attempt.report_metadata_json, dict) and attempt.report_metadata_json.get("ai_ready")):
            status_str = "COMPLETED"
            progress = 100
            message = "Psychometric and cognitive evaluation completed successfully."
        elif has_evaluated_report:
            status_str = "PROCESSING"
            progress = 85
            message = "Cognitive score analysis ready. AI mentorship synthesis in progress..."
        elif attempt.status == AttemptStatus.SUBMITTED:
            status_str = "PROCESSING"
            progress = 70
            message = "Synthesizing 12 psychometric matrices, IRT latent ability, and AI mentorship guidance..."
        else:
            status_str = attempt.status.value if hasattr(attempt.status, "value") else str(attempt.status)
            progress = 30
            message = "Evaluating exam submission..."

        return {
            "attempt_id": str(attempt_id),
            "status": status_str,
            "is_ready": is_ready,
            "is_failed": False,
            "can_retry": False,
            "progress_percentage": progress,
            "message": message,
            "submitted_at": attempt.submitted_at.isoformat() if attempt.submitted_at else None,
            "raw_score": attempt.total_score,
            "total_questions": attempt.total_questions,
        }

    async def retry_attempt_evaluation(self, attempt_id: int) -> Dict[str, Any]:
        """Manually retries evaluation for a failed or pending attempt."""
        import asyncio
        from app.engine.post_submission_pipeline import run_post_submission_pipeline, _IN_FLIGHT_PIPELINES
        attempt = await self.session.get(ExamAttempt, attempt_id)
        if not attempt:
            raise HTTPException(status_code=404, detail="Attempt not found.")

        attempt.status = AttemptStatus.SUBMITTED
        attempt.report_metadata_json = None
        self.session.add(attempt)
        await self.session.commit()

        # Remove from in-flight caches to allow immediate re-run
        _IN_FLIGHT_PIPELINES.discard(attempt_id)
        _RETRIGGERED_ATTEMPTS.discard(attempt_id)

        from app.cache import invalidate_attempt_cache
        await invalidate_attempt_cache(attempt_id, attempt.user_id)

        # Launch pipeline
        asyncio.create_task(run_post_submission_pipeline(attempt_id))

        return {
            "attempt_id": str(attempt_id),
            "status": "SUBMITTED",
            "message": "Evaluation re-triggered successfully. Processing in progress."
        }

    async def get_user_cumulative_aggregate_report(
        self, user_id: int, force_recompute: bool = False
    ) -> Dict[str, Any]:
        """Synthesizes or retrieves the multi-exam cumulative psychometric report with cross-exam progression charts."""
        from app.cache import get_cache, build_cache_key
        cache = get_cache()
        cache_key = build_cache_key("analytics:cumulative", str(user_id))

        if not force_recompute:
            cached_data = await cache.get(cache_key)
            if cached_data is not None:
                return cached_data

        from app.engine.cumulative_analytics_aggregator import CumulativeAnalyticsAggregator
        report = await CumulativeAnalyticsAggregator.compute_user_cumulative_report(
            session=self.session,
            user_id=user_id,
            force_recompute=force_recompute,
        )
        if report:
            await cache.set(cache_key, report, ttl_seconds=5)
        return report

    async def get_user_cumulative_aggregate_markdown(
        self, user_id: int
    ) -> Response:
        """Retrieves the formatted Markdown audit report for all evaluated exams cumulatively."""
        from app.engine.cumulative_analytics_aggregator import CumulativeAnalyticsAggregator
        rep = await CumulativeAnalyticsAggregator.compute_user_cumulative_report(
            session=self.session,
            user_id=user_id,
        )
        md_content = rep.get("markdown_audit") or "# Cumulative Psychometric Audit Report"
        return Response(content=md_content, media_type="text/markdown")

    async def _resolve_question_subjects(
        self, questions: List[tuple]
    ) -> Dict[int, Optional[str]]:
        """Subject name per question id from the syllabus, for (question_id, subtopic_id, section_code, _) tuples.

        Order: primary hierarchy link → subtopic's topic's subject → question section code. None when none
        applies; callers then fall back to the paper's subject code for that row.
        """
        from app.db.models.hierarchy import Subject, Topic, Subtopic
        from app.db.models.hierarchy_link import QuestionHierarchyLink

        question_ids = list({q[0] for q in questions if q[0]})
        subtopic_ids = list({q[1] for q in questions if q[1]})

        q_to_subject: Dict[int, str] = {}
        if question_ids:
            links_stmt = (
                select(QuestionHierarchyLink.question_id, Subject.name)
                .join(Subject, col(QuestionHierarchyLink.subject_id) == col(Subject.id))
                .where(col(QuestionHierarchyLink.question_id).in_(question_ids))
                .order_by(col(QuestionHierarchyLink.is_primary).desc())
            )
            for q_id, subj_name in (await self.session.exec(links_stmt)).all():
                if q_id not in q_to_subject:
                    q_to_subject[q_id] = subj_name

        subt_to_subject: Dict[int, str] = {}
        if subtopic_ids:
            subt_stmt = (
                select(Subtopic.id, Subject.name)
                .join(Topic, col(Subtopic.topic_id) == col(Topic.id))
                .join(Subject, col(Topic.subject_id) == col(Subject.id))
                .where(col(Subtopic.id).in_(subtopic_ids))
            )
            for s_id, subj_name in (await self.session.exec(subt_stmt)).all():
                subt_to_subject[s_id] = subj_name

        resolved: Dict[int, Optional[str]] = {}
        for q_id, subtopic_id, section_code, _ in questions:
            name = q_to_subject.get(q_id) or (subt_to_subject.get(subtopic_id) if subtopic_id else None)
            if not name and section_code and section_code not in ("DEFAULT", "GS-I", "GS1"):
                name = section_code
            resolved[q_id] = name
        return resolved

    async def get_platform_subject_accuracy(self) -> Dict[str, Dict[str, Any]]:
        """Accuracy per subject across all students' answered exam questions, keyed by subject display name.

        Only subjects with at least PLATFORM_MIN_ANSWERS answers are included, so a handful of
        responses doesn't pose as a platform average. Cached for an hour (shared by all users).
        """
        from app.cache import get_cache, build_cache_key
        from sqlmodel import func, case
        from app.db.models.analytics import ExamQuestionResponse
        from app.db.models.hierarchy import Exam
        from app.db.models.question import Question

        cache = get_cache()
        cache_key = build_cache_key("analytics:platform_subject_accuracy")
        cached_val = await cache.get(cache_key)
        if cached_val is not None:
            return cached_val

        stmt = (
            select(
                Question.id,
                Question.subtopic_id,
                Question.section_code,
                Exam.subject_code,
                func.count(ExamQuestionResponse.id),
                func.sum(case((col(ExamQuestionResponse.is_correct).is_(True), 1), else_=0)),
            )
            .join(Question, col(ExamQuestionResponse.question_id) == col(Question.id))
            .join(Exam, col(Question.exam_id) == col(Exam.id), isouter=True)
            .where(col(ExamQuestionResponse.selected_option_id).is_not(None))
            .group_by(Question.id, Question.subtopic_id, Question.section_code, Exam.subject_code)
        )
        rows = (await self.session.exec(stmt)).all()
        resolved = await self._resolve_question_subjects([(r[0], r[1], r[2], r[3]) for r in rows])

        stats: Dict[str, Dict[str, Any]] = {}
        for q_id, _, _, exam_subject, answered, correct in rows:
            key = _bucket_subject(stats, resolved.get(q_id) or exam_subject or "General Studies")
            stats[key]["total_attempted"] += int(answered or 0)
            stats[key]["total_correct"] += int(correct or 0)

        result = {
            v["subject"]: {
                "accuracy": round(v["total_correct"] * 100 / v["total_attempted"]),
                "total_attempted": v["total_attempted"],
            }
            for v in stats.values()
            if v["total_attempted"] >= PLATFORM_MIN_ANSWERS
        }
        await cache.set(cache_key, result, ttl_seconds=3600)
        return result

    async def get_user_subject_performance(self, user_id: int) -> list[dict]:
        """Calculates subject accuracy percentages for a user from study activities and exam responses."""
        from app.cache import get_cache, build_cache_key
        cache = get_cache()
        cache_key = build_cache_key("analytics:subj_perf", str(user_id))

        cached_val = await cache.get(cache_key)
        if cached_val is not None:
            return cached_val

        from app.db.models.study_plan import StudyActivity
        from app.db.models.analytics import ExamAttempt, ExamQuestionResponse
        from app.db.models.hierarchy import Exam
        from app.db.models.question import Question

        standard_subjects = STANDARD_SUBJECTS
        stats: dict[str, dict] = {}
        for s in standard_subjects:
            stats[s.lower()] = {'subject': s, 'total_attempted': 0, 'total_correct': 0}

        # 1. Aggregate from StudyActivities
        acts_stmt = select(StudyActivity).where(StudyActivity.user_id == user_id)
        acts = (await self.session.exec(acts_stmt)).all()
        for act in acts:
            if act.subject:
                raw_subj = act.subject.strip()
                sub_key = raw_subj.lower()
                matched = None
                for std in standard_subjects:
                    if std.lower() in sub_key or sub_key in std.lower():
                        matched = std.lower()
                        break
                if not matched:
                    title_subj = raw_subj.title()
                    matched = title_subj.lower()
                    if matched not in stats:
                        stats[matched] = {'subject': title_subj, 'total_attempted': 0, 'total_correct': 0}

                stats[matched]['total_attempted'] += (act.questions_attempted or 0)
                stats[matched]['total_correct'] += (act.questions_correct or 0)

        # 2. Aggregate from ExamQuestionResponses
        eq_stmt = (
            select(ExamQuestionResponse, Question, Exam.subject_code)
            .join(ExamAttempt, col(ExamQuestionResponse.attempt_id) == col(ExamAttempt.id))
            .join(Question, col(ExamQuestionResponse.question_id) == col(Question.id))
            .join(Exam, col(ExamAttempt.exam_id) == col(Exam.id))
            .where(col(ExamAttempt.user_id) == user_id)
            .where(col(ExamQuestionResponse.selected_option_id).is_not(None))
        )
        eq_results = (await self.session.exec(eq_stmt)).all()

        resolved = await self._resolve_question_subjects(
            [(q.id, q.subtopic_id, q.section_code, exam_subject) for _, q, exam_subject in eq_results if q]
        )
        for eq_resp, question, exam_subject in eq_results:
            matched_key = _bucket_subject(stats, resolved.get(question.id) or exam_subject or "General Studies")
            stats[matched_key]['total_attempted'] += 1
            if eq_resp.is_correct:
                stats[matched_key]['total_correct'] += 1

        result = []
        for key, val in stats.items():
            att = val['total_attempted']
            corr = val['total_correct']
            acc = round((corr / att) * 100) if att > 0 else 0
            result.append({
                'subject': val['subject'],
                'accuracy': acc,
                'total_attempted': att,
                'total_correct': corr
            })

        await cache.set(cache_key, result, ttl_seconds=900)
        return result

    async def get_predicted_rank(self, user_id: int) -> Dict[str, Any]:
        """
        Calculates the candidate's All India Rank (AIR) and Percentile prediction
        for UPSC CSE Prelims using Weighted Moving Average (WMA) and UPSC historical cutoffs.
        Caches payload in Redis for 15 minutes.
        """
        from app.cache import get_cache, build_cache_key
        cache = get_cache()
        cache_key = build_cache_key("analytics:rank", str(user_id))

        cached_val = await cache.get(cache_key)
        if cached_val is not None:
            return cached_val

        # Fetch user's completed or evaluated exam attempts ordered by submitted_at desc
        stmt = (
            select(ExamAttempt)
            .where(ExamAttempt.user_id == user_id)
            .where(col(ExamAttempt.status).in_([AttemptStatus.SUBMITTED, AttemptStatus.EVALUATED]))
            .order_by(col(ExamAttempt.submitted_at).desc())
            .limit(5)
        )
        attempts = (await self.session.exec(stmt)).all()

        total_candidates = 500000
        max_marks = 200.0

        if attempts:
            recent_attempts = list(reversed(attempts))
            n = len(recent_attempts)
            
            weighted_sum = 0.0
            weight_total = 0
            for i, att in enumerate(recent_attempts, start=1):
                score = att.total_score or 0.0
                max_p = att.max_possible_score or 200.0
                normalized_score = (score / max_p) * max_marks if max_p > 0 else 0.0
                
                weighted_sum += normalized_score * i
                weight_total += i
            
            wma_score = round(weighted_sum / weight_total, 2)
            confidence = "HIGH" if n >= 3 else "MEDIUM"
        else:
            subj_perf = await self.get_user_subject_performance(user_id)
            tot_att = sum(s["total_attempted"] for s in subj_perf)
            tot_corr = sum(s["total_correct"] for s in subj_perf)
            if tot_att > 0:
                acc_pct = tot_corr / tot_att
                wma_score = round(acc_pct * 160.0, 2)
                confidence = "MEDIUM"
            else:
                # Nothing answered yet: no projection rather than an invented score
                result = {
                    "exam_code": "UPSC_CSE",
                    "exam_name": "UPSC CSE Prelims",
                    "moving_average_score": None,
                    "predicted_percentile": None,
                    "top_percentage": None,
                    "predicted_rank": None,
                    "confidence_level": "INSUFFICIENT_DATA",
                    "total_candidates": total_candidates,
                    "attempts_analyzed": 0,
                }
                await cache.set(cache_key, result, ttl_seconds=900)
                return result

        predicted_percentile = _upsc_percentile(wma_score)
        top_percentage = round(max(0.01, 100.0 - predicted_percentile), 1)
        predicted_rank = max(1, int(total_candidates * (top_percentage / 100.0)))

        result = {
            "exam_code": "UPSC_CSE",
            "exam_name": "UPSC CSE Prelims",
            "moving_average_score": wma_score,
            "predicted_percentile": predicted_percentile,
            "top_percentage": top_percentage,
            "predicted_rank": predicted_rank,
            "confidence_level": confidence,
            "total_candidates": total_candidates,
            "attempts_analyzed": len(attempts),
        }
        await cache.set(cache_key, result, ttl_seconds=900)
        return result

    async def get_monthly_benchmark(self, user_id: int) -> Dict[str, Any]:
        """
        Synthesizes the National Benchmarking & Monthly Performance Report.
        Calculates dynamic predicted AIR, overall percentile, percentile growth delta,
        Exam Readiness Index (0-100), and subject accuracy vs national averages.
        Caches payload in Redis for 15 minutes.
        """
        from app.cache import get_cache, build_cache_key
        cache = get_cache()
        cache_key = build_cache_key("analytics:monthly_benchmark", str(user_id))

        cached_val = await cache.get(cache_key)
        if cached_val is not None:
            return cached_val

        # Run independent sub-operations concurrently
        rank_data_task = self.get_predicted_rank(user_id)
        subj_perf_task = self.get_user_subject_performance(user_id)
        prof_res_task = self.session.exec(select(UserSkillProfile).where(UserSkillProfile.user_id == user_id))
        user_obj_task = self.session.get(User, user_id)

        rank_data, subj_perf, prof_res, user_obj = await asyncio.gather(
            rank_data_task,
            subj_perf_task,
            prof_res_task,
            user_obj_task
        )

        overall_percentile = rank_data["predicted_percentile"]
        predicted_rank = rank_data["predicted_rank"]
        top_percentage = rank_data["top_percentage"]

        # Real platform activity: students with a test started in the last 30 days
        now_dt = datetime.now(timezone.utc)
        active_stmt = select(func.count(func.distinct(ExamAttempt.user_id))).where(
            col(ExamAttempt.started_at) >= now_dt - timedelta(days=30)
        )
        active_aspirants = int((await self.session.exec(active_stmt)).one() or 0)

        # Overall accuracy from what the student actually answered (None when nothing yet)
        tot_att = sum(s["total_attempted"] for s in subj_perf)
        tot_corr = sum(s["total_correct"] for s in subj_perf)
        overall_accuracy = round((tot_corr / tot_att) * 100, 1) if tot_att > 0 else None

        profile = prof_res.first()
        icrs_score = profile.cumulative_icrs if (profile and profile.cumulative_icrs is not None) else None

        readiness_index = _readiness_index(overall_accuracy, tot_att, rank_data["attempts_analyzed"], icrs_score)
        if readiness_index is None:
            readiness_status = "Take a test to see your exam readiness"
        elif readiness_index >= 80:
            readiness_status = "High probability of clearing Prelims cutoff"
        elif readiness_index >= 65:
            readiness_status = "Moderate probability - Focus on weak subtopics"
        else:
            readiness_status = "Revision required - Below projected Prelims cutoff threshold"

        # Month range: signup month .. current month, last 6 at most
        signup_dt = user_obj.created_at if (user_obj and user_obj.created_at) else now_dt
        if signup_dt.tzinfo is None:
            signup_dt = signup_dt.replace(tzinfo=timezone.utc)
        month_tuples = []
        y, m = signup_dt.year, signup_dt.month
        while (y, m) <= (now_dt.year, now_dt.month):
            month_tuples.append((y, m))
            y, m = (y + 1, 1) if m == 12 else (y, m + 1)
        month_tuples = month_tuples[-6:]

        # Each month's figures come from that month's submitted tests only; a month without tests stays empty
        first_month = datetime(month_tuples[0][0], month_tuples[0][1], 1, tzinfo=timezone.utc)
        month_attempts_stmt = select(
            ExamAttempt.submitted_at, ExamAttempt.total_score, ExamAttempt.max_possible_score,
            ExamAttempt.total_correct, ExamAttempt.total_incorrect,
        ).where(
            ExamAttempt.user_id == user_id,
            col(ExamAttempt.status).in_([AttemptStatus.SUBMITTED, AttemptStatus.EVALUATED]),
            col(ExamAttempt.submitted_at) >= first_month,
        )
        by_month: Dict[tuple, Dict[str, float]] = {}
        for submitted_at, score, max_p, correct, incorrect in (await self.session.exec(month_attempts_stmt)).all():
            if not submitted_at:
                continue
            bucket = by_month.setdefault((submitted_at.year, submitted_at.month), {"norm": 0.0, "n": 0, "correct": 0, "answered": 0})
            max_p = max_p or 200.0
            bucket["norm"] += ((score or 0.0) / max_p) * 200.0 if max_p > 0 else 0.0
            bucket["n"] += 1
            bucket["correct"] += correct or 0
            bucket["answered"] += (correct or 0) + (incorrect or 0)

        monthly_growth_curve = []
        for y, m in month_tuples:
            b = by_month.get((y, m))
            if b and b["n"]:
                month_acc = round(b["correct"] * 100.0 / b["answered"], 1) if b["answered"] else None
                monthly_growth_curve.append({
                    "month": datetime(y, m, 1).strftime("%b %Y"),
                    "percentile": _upsc_percentile(b["norm"] / b["n"]),
                    "readiness_index": _readiness_index(month_acc, b["answered"], b["n"], icrs_score),
                    "tests": b["n"],
                })
            else:
                monthly_growth_curve.append({
                    "month": datetime(y, m, 1).strftime("%b %Y"),
                    "percentile": None,
                    "readiness_index": None,
                    "tests": 0,
                })

        # Change since last calendar month, only when both months have tests
        prev_month_percentile = None
        percentile_delta = None
        if len(monthly_growth_curve) > 1:
            cur_pt, prev_pt = monthly_growth_curve[-1], monthly_growth_curve[-2]
            if cur_pt["percentile"] is not None and prev_pt["percentile"] is not None:
                prev_month_percentile = prev_pt["percentile"]
                percentile_delta = round(cur_pt["percentile"] - prev_pt["percentile"], 1)

        # Subject accuracy vs the average of all students on the platform (None until enough answers)
        platform = await self.get_platform_subject_accuracy()
        subject_benchmark = [
            {
                "subject": s["subject"],
                "user_accuracy": s["accuracy"],
                "national_avg_accuracy": (platform.get(s["subject"]) or {}).get("accuracy"),
                "total_attempted": s["total_attempted"],
            }
            for s in subj_perf
            if s["total_attempted"] > 0
        ]

        result = {
            "period": now_dt.strftime("%B %Y"),
            "predicted_rank": predicted_rank,
            "top_percentage": top_percentage,
            "active_aspirants": active_aspirants,
            "overall_percentile": overall_percentile,
            "previous_month_percentile": prev_month_percentile,
            "percentile_delta": percentile_delta,
            "readiness_index": readiness_index,
            "readiness_status": readiness_status,
            "confidence_level": rank_data["confidence_level"],
            "attempts_analyzed": rank_data["attempts_analyzed"],
            "overall_accuracy": overall_accuracy,
            "monthly_growth_curve": monthly_growth_curve,
            "subject_benchmark": subject_benchmark,
        }
        await cache.set(cache_key, result, ttl_seconds=900)
        return result




