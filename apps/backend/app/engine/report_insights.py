import uuid
from typing import Dict, Any, Optional

from app.schemas.report_llm_schemas import (
    CognitiveDiagnosticInsight,
    ActionableStudyTask,
    PriorityEnum,
    ActivityTypeEnum,
)


class ReportInsights:
    """Writes the report's summary, advice and study tasks from the pre-calculated metrics, by fixed rules (no AI)."""

    @classmethod
    def rule_based_insight(
        cls,
        candidate_info: Dict[str, Any],
        exam_info: Dict[str, Any],
        precalculated_metrics: Dict[str, Any],
    ) -> Dict[str, Any]:
        """The insight for one attempt or for all of a student's exams, in the CognitiveDiagnosticInsight shape."""
        return cls._build({
            "candidate": candidate_info,
            "exam_metadata": exam_info,
            "precalculated_metrics": precalculated_metrics,
        })

    @classmethod
    def _build(cls, payload: Dict[str, Any]) -> Dict[str, Any]:
        """Generates schema-compliant, data-grounded diagnostic insight deterministically without jargon."""
        metrics = payload.get("precalculated_metrics", {})
        exam_meta = payload.get("exam_metadata", {})
        scoring = metrics.get("scoring", {})
        psy = metrics.get("psychometrics", {})
        unatt = metrics.get("unattempted_analysis", {})
        weak_tax = metrics.get("weak_taxonomy_areas", [])
        strong_tax = metrics.get("strong_taxonomy_areas", [])
        dist_traps = metrics.get("distractor_vulnerability", {})
        blooms = metrics.get("blooms_mastery", {})

        net_score = float(scoring.get("net_score", 0.0))
        max_score = float(scoring.get("max_score", 200.0))
        cutoff = float(scoring.get("qualifying_cutoff", 92.0))
        margin = round(net_score - cutoff, 2)
        acc_pct = float(scoring.get("accuracy_percentage", 50.0))
        pos_marks = float(scoring.get("gross_positive_marks", 0.0))
        neg_marks = float(scoring.get("negative_marks_lost", 0.0))
        attempted_count = int(scoring.get("attempted_count", 0))
        pacing_status = psy.get("pacing_status", "BALANCED_PACING")

        # 1. Executive Summary & Verdict
        if margin >= 10.0:
            verdict = f"Well Above Qualifying Cutoff (+{margin:.2f} Marks) - Top Contender Trajectory"
            summary = f"Exceptional performance securing {net_score:.2f} net marks with {acc_pct:.1f}% accuracy across {attempted_count} attempted questions. High tactical discipline and strong conceptual stability demonstrated throughout the test."
        elif margin >= 0:
            verdict = f"Qualifying Cutoff Benchmark Cleared (+{margin:.2f} Marks) - Competitive Trajectory"
            summary = f"Solid test execution achieving {net_score:.2f} net marks, successfully clearing the qualifying benchmark by {margin:.2f} marks. Continued focus on reducing unforced distractor errors will solidify your rank buffer."
        elif margin >= -15.0:
            verdict = f"Near Cutoff Margin ({margin:.2f} Marks) - High Recovery Potential"
            summary = f"Scored {net_score:.2f} net marks ({abs(margin):.2f} marks below target benchmark). Analysis indicates this deficit was primarily driven by {neg_marks:.2f} negative marks lost to distractor traps and unattempted bottleneck questions."
        else:
            verdict = f"Below Cutoff Benchmark ({margin:.2f} Marks) - Foundation & Pacing Focus Needed"
            summary = f"Completed the test with {net_score:.2f} net marks, {abs(margin):.2f} marks below the qualifying benchmark. Start with the weak topics listed below."

        # 2. Tactical Strengths
        strengths = []
        if strong_tax:
            top_s = [s.get("subject") or s.get("topic") for s in strong_tax[:2] if s.get("subject") or s.get("topic")]
            if top_s:
                strengths.append(f"Demonstrated solid concept command and high accuracy in {', '.join(top_s)}.")
        if psy.get("gti_category") in ("HIGH_CONFIDENCE_METHODICAL", "CONTROLLED_CALCULATED_RISK"):
            strengths.append("Disciplined gut-instinct with minimal impulsive guessing errors under pressure.")
        if psy.get("oeei_score_pct", 0) >= 65.0:
            strengths.append(f"Tactical option elimination conversion at {psy.get('oeei_score_pct'):.1f}%, effectively filtering out weak distractors.")
        if not strengths:
            strengths.append(f"Maintained active engagement across {attempted_count} questions.")

        # 3. Critical Vulnerabilities
        vulnerabilities = []
        if weak_tax:
            top_w = [w.get("topic") or w.get("subject") for w in weak_tax[:2] if w.get("topic") or w.get("subject")]
            if top_w:
                vulnerabilities.append(f"Accuracy dropped below target threshold in {', '.join(top_w)}.")
        if dist_traps.get("high_closeness_traps_fallen", 0) >= 4:
            vulnerabilities.append(f"Fell for {dist_traps.get('high_closeness_traps_fallen')} near-miss distractor traps.")
        if psy.get("negative_switches_count", 0) >= 2:
            vulnerabilities.append(f"Second-guessing penalty: switched {psy.get('negative_switches_count')} answers from correct to incorrect, costing marks.")
        if "BOTTLENECK" in pacing_status or "OVERTHINK" in pacing_status:
            vulnerabilities.append("Early-exam overthinking bottlenecks created severe time starvation in the final quarter.")
        if not vulnerabilities:
            vulnerabilities.append("No major weak spot stood out in this test.")

        # 4. Pacing & Unattempted Diagnosis
        time_starved = unatt.get("time_starved", 0)
        hesitated = unatt.get("hesitated_abandoned", 0)
        strategic = unatt.get("strategic_skip", 0)
        wasted_sec = unatt.get("wasted_time_on_abandoned_sec", 0)

        pacing_diag = (
            f"Overall Pacing Profile: {pacing_status.replace('_', ' ').title()}"
            + (f" averaging {float(psy['avg_seconds_per_question']):.1f}s/question. " if psy.get("avg_seconds_per_question") is not None else ". ")
            + f"Of the {scoring.get('unattempted_count', 0)} unattempted questions, {time_starved} were Time-Starved (ran out of time before reading), "
            f"{hesitated} were Hesitated & Abandoned ({round(wasted_sec/60.0, 1)} minutes spent reading without reaching an elimination decision), "
            f"and {strategic} were Strategic Safe Skips."
        )

        # 5. Distractor Trap Critique
        dist_critique = (
            f"Trap Resistance: Fallen for {dist_traps.get('high_closeness_traps_fallen', 0)} near-miss traps and "
            f"{dist_traps.get('inverse_fact_traps_fallen', 0)} inverted-fact statements. "
            f"Second-guessing index reflects {psy.get('positive_switches_count', 0)} rewarding switches vs {psy.get('negative_switches_count', 0)} costly switches. "
            f"Recommendation: Implement a mandatory 15-second keyword verification check on statement options before confirming."
        )

        # 6. Generate 11 Dedicated Jargon-Free Metric Insights
        score_insight = (
            f"Net score of {net_score:.2f}/{max_score:.2f} ({acc_pct:.1f}% accuracy). "
            f"Earned +{pos_marks:.2f} marks from accurate answers while conceding -{neg_marks:.2f} marks to negative penalty."
        )

        # Each line states the measured value and a verdict that follows from it; a metric that
        # wasn't measured says so rather than borrowing a default number.
        def _num(source: Dict[str, Any], key: str) -> Optional[float]:
            val = source.get(key)
            try:
                return float(val) if val is not None else None
            except (TypeError, ValueError):
                return None

        perc = _num(psy, "percentile_rank")
        if perc is None:
            knowledge_insight = "Knowledge percentile was not measured for this test."
        else:
            knowledge_verdict = (
                "Strong command of standard questions; keep sharpening nuanced applications."
                if perc >= 70 else
                "A solid base with room to sharpen nuanced analytical questions."
                if perc >= 40 else
                "Core concepts need reinforcement before moving to harder questions."
            )
            knowledge_insight = f"Knowledge mastery sits at the {perc:.1f}th percentile benchmark. {knowledge_verdict}"

        gti = _num(psy, "gti_aggregate")
        if gti is None:
            guessing_insight = "Guessing risk was not measured for this test."
        else:
            gti_pct = gti * 100.0
            guessing_verdict = (
                "Very little blind guessing under exam pressure."
                if gti_pct <= 20 else
                "Some guessing: mark uncertain questions and revisit them before answering."
                if gti_pct <= 40 else
                "High guessing: skip questions you can't narrow down to two options."
            )
            guessing_insight = f"Guessing risk measured at {gti_pct:.1f}%. {guessing_verdict}"

        avg_sec = _num(psy, "avg_seconds_per_question")
        if "BOTTLENECK" in pacing_status or "OVERTHINK" in pacing_status:
            pacing_verdict = "Too much time went on some questions; set a per-question time cap."
        elif "RUSH" in pacing_status or "IMPULS" in pacing_status:
            pacing_verdict = "Some answers were rushed; slow down on statement-based questions."
        elif pacing_status in ("BALANCED_PACING", "OPTIMAL_SUSTAINED_PACING"):
            pacing_verdict = "Time was spread evenly across the test."
        else:
            pacing_verdict = ""
        pacing_insight = (
            f"Pacing profile is {pacing_status.replace('_', ' ').title()}"
            + (f" averaging {avg_sec:.1f}s per question." if avg_sec is not None else ".")
            + (f" {pacing_verdict}" if pacing_verdict else "")
        )

        oeei_val = _num(psy, "oeei_score_pct")
        if oeei_val is None:
            elimination_insight = "Option elimination was not measured for this test."
        else:
            elimination_verdict = (
                "Unlikely options were ruled out well, turning 50:50 dilemmas into marks."
                if oeei_val >= 65 else
                "Elimination worked on some questions; aim to rule out two options before answering."
                if oeei_val >= 40 else
                "Elimination needs work: rule out at least two options before choosing."
            )
            elimination_insight = f"Option elimination efficiency reached {oeei_val:.1f}%. {elimination_verdict}"

        satoi_val = _num(psy, "satoi_score")
        if satoi_val is None:
            stamina_insight = "Cognitive stamina was not measured for this test."
        else:
            stamina_verdict = (
                "Focus and decision quality held steady to the end."
                if satoi_val >= 75 else
                "Some drop in decision quality later in the test."
                if satoi_val >= 50 else
                "Focus faded noticeably in the later part of the test."
            )
            stamina_insight = f"Cognitive stamina rating is {satoi_val:.0f}/100. {stamina_verdict}"

        pos_sw = int(psy.get("positive_switches_count", 0))
        neg_sw = int(psy.get("negative_switches_count", 0))
        decision_insight = (
            f"Answer review pattern: {pos_sw} switches gained marks while {neg_sw} switches proved costly. "
            f"Trust calibrated initial instincts when reviewing flagged multi-statement questions."
        )

        icrs_val = _num(psy, "icrs_score")
        readiness_insight = (
            f"Overall exam readiness scored {icrs_val:.0f}/100. "
            f"Synthesizes attempt volume, accuracy, and tactical discipline relative to competitive qualification benchmarks."
            if icrs_val is not None else
            "Overall exam readiness was not measured for this test."
        )

        blooms_parts = [
            f"{label} {val:.1f}%"
            for label, val in (
                ("Fact Recall", _num(blooms, "fact_recall_accuracy")),
                ("Conceptual Analysis", _num(blooms, "conceptual_analysis_accuracy")),
                ("Critical Evaluation", _num(blooms, "critical_evaluation_accuracy")),
            )
            if val is not None
        ]
        thinking_insight = (
            f"Cognitive thinking profile (accuracy): {', '.join(blooms_parts)}."
            if blooms_parts else
            "Thinking-skill breakdown was not measured for this test."
        )

        traps_fallen = int(dist_traps.get("high_closeness_traps_fallen", 0))
        trap_insight = (
            f"Encountered {traps_fallen} near-miss traps. "
            f"Carefully scrutinizing qualifier keywords (e.g. 'all', 'only', 'primarily') will safeguard against subtle distractor lures."
        )

        memory_insight = (
            f"Concept stability indicates {len(weak_tax)} high-priority topic areas entering their optimal revision window for spaced review."
        )

        # 7. Actionable Study Plan Tasks (Exactly 4 high-yield tasks)
        study_tasks = []
        for idx, wt in enumerate(weak_tax[:4], start=1):
            t_subj = wt.get("subject", "General Studies")
            t_name = wt.get("topic", "Core Concepts")
            t_sub = wt.get("subtopic")
            t_acc = wt.get("accuracy", 35.0)
            missed_qs = wt.get("missed_questions", [])

            study_tasks.append(
                ActionableStudyTask(
                    task_id=f"task_{idx}_{uuid.uuid4().hex[:6]}",
                    title=f"Targeted Concept Revision: {t_name}",
                    subject=t_subj,
                    topic=t_name,
                    subtopic=t_sub,
                    activity_type=ActivityTypeEnum.CONCEPT_REVISION if t_acc < 45.0 else ActivityTypeEnum.TARGETED_MCQ_PRACTICE,
                    priority=PriorityEnum.CRITICAL if t_acc < 40.0 else PriorityEnum.HIGH,
                    allocated_time_minutes=45 if t_acc < 40.0 else 30,
                    due_in_days=min(7, idx + 1),
                    reasoning=f"Accuracy was {t_acc:.1f}% in this exam with {len(missed_qs)} missed/trapped questions.",
                    action_checklist=[
                        f"Review core textbook notes & syllabus chapter for {t_name}",
                        f"Examine step-by-step solution breakdowns for missed exam items",
                        f"Practice 15 timed MCQs focusing strictly on option elimination in {t_name}",
                    ],
                    linked_question_numbers=missed_qs,
                    is_added_to_plan=False,
                )
            )

        fallback_templates = [
            (
                "Mock Error Log Consolidation & Review",
                "General Studies",
                "Comprehensive Review",
                "Distractor Traps",
                ActivityTypeEnum.ERROR_LOG_AUDIT,
                PriorityEnum.HIGH,
                30,
                2,
                "Consolidate learning from switched and near-miss questions before the next test.",
                [
                    "Review step-by-step solutions for all incorrect questions",
                    "Log high-closeness distractor traps in your personal revision diary",
                    "Verify key takeaway concepts for recurring question patterns",
                ],
            ),
            (
                "Option Elimination & 50:50 Dilemma Drill",
                "General Studies",
                "Tactical MCQ Strategy",
                "Elimination Precision",
                ActivityTypeEnum.TARGETED_MCQ_PRACTICE,
                PriorityEnum.HIGH,
                40,
                3,
                "Sharpen tactical elimination skills to convert 50:50 choices into consistent score gains.",
                [
                    "Identify and eliminate 2 clearly implausible options before analyzing remaining choices",
                    "Watch out for absolute qualifiers like 'always', 'all', 'never'",
                    "Complete a 15-question speed drill under strict 45-second timer constraints",
                ],
            ),
            (
                "High-Yield Concept Spaced Retention Booster",
                "General Studies",
                "Core Syllabus Mastery",
                "Spaced Review",
                ActivityTypeEnum.FLASHCARD_SPACED_REVIEW,
                PriorityEnum.MEDIUM,
                30,
                4,
                "Prevent memory decay in high-frequency exam syllabus themes.",
                [
                    "Run through active recall summaries for weak topic areas",
                    "Re-attempt previously missed questions without looking at solutions",
                    "Create condensed 1-page formula/concept summary sheets",
                ],
            ),
            (
                "First-Pass Pacing & Speed Management Drill",
                "General Studies",
                "Exam Temperament",
                "Time Allocation",
                ActivityTypeEnum.PACING_DRILL,
                PriorityEnum.MEDIUM,
                35,
                5,
                "Calibrate time per question to prevent late-stage exam time bottlenecks.",
                [
                    "Practice 25 questions in a single unbroken 25-minute sprint",
                    "Mark tough 3-statement questions for round 2 within 15 seconds",
                    "Review time-efficiency ratio to maintain < 55s average per question",
                ],
            ),
        ]

        while len(study_tasks) < 4:
            tmpl_idx = len(study_tasks)
            t_title, t_sub, t_top, t_subtop, t_act, t_pri, t_dur, t_due, t_rea, t_chk = fallback_templates[tmpl_idx % len(fallback_templates)]
            study_tasks.append(
                ActionableStudyTask(
                    task_id=f"task_{tmpl_idx + 1}_{uuid.uuid4().hex[:6]}",
                    title=t_title,
                    subject=t_sub,
                    topic=t_top,
                    subtopic=t_subtop,
                    activity_type=t_act,
                    priority=t_pri,
                    allocated_time_minutes=t_dur,
                    due_in_days=t_due,
                    reasoning=t_rea,
                    action_checklist=t_chk,
                    linked_question_numbers=[],
                    is_added_to_plan=False,
                )
            )

        study_tasks = study_tasks[:4]

        # 8. Closing Mentorship Advice
        closing = (
            "Remember that test series scores are diagnostic stepping stones, not final verdicts. "
            "By executing these targeted revision tasks and managing your first-pass pacing, you will steadily expand your rank buffer!"
        )

        insight_obj = CognitiveDiagnosticInsight(
            executive_summary=summary,
            benchmark_verdict=verdict,
            tactical_strengths=strengths,
            critical_vulnerabilities=vulnerabilities,
            pacing_and_unattempted_diagnosis=pacing_diag,
            distractor_trap_critique=dist_critique,
            score_and_accuracy_insight=score_insight,
            knowledge_depth_insight=knowledge_insight,
            guessing_and_confidence_insight=guessing_insight,
            pacing_and_time_insight=pacing_insight,
            elimination_skill_insight=elimination_insight,
            stamina_and_consistency_insight=stamina_insight,
            decision_confidence_insight=decision_insight,
            exam_readiness_insight=readiness_insight,
            thinking_levels_insight=thinking_insight,
            trap_resistance_insight=trap_insight,
            memory_retention_insight=memory_insight,
            study_plan_tasks=study_tasks,
            closing_mentorship_advice=closing,
        )
        return insight_obj.model_dump()

