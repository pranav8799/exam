"""The test report a student downloads as a PDF.

Built from the same report the analytics page shows, so the score, subjects and answers always agree
with the screen. Everything is written by fixed rules (no AI), in plain English. Time taken is left out
on purpose: many attempts store the default 60 seconds for every question, so it can't be trusted.
"""
import io
import unicodedata
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfgen.canvas import Canvas
from reportlab.platypus import CondPageBreak, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from app.services.scoring import awarded

LOGO = Path(__file__).parent / "assets" / "logo.jpeg"
SITE = "examplanner.in"

NAVY = colors.HexColor("#0D1B3E")
GRID = colors.HexColor("#CCD3E6")
RED = colors.HexColor("#DA2335")
GREY = colors.HexColor("#808080")

TITLE = ParagraphStyle("title", fontName="Helvetica-Bold", fontSize=18, leading=22, alignment=TA_CENTER, spaceAfter=6)
H2 = ParagraphStyle("h2", fontName="Helvetica-Bold", fontSize=14, leading=18, spaceBefore=12, spaceAfter=5)
BODY = ParagraphStyle("body", fontName="Helvetica", fontSize=10, leading=13, spaceAfter=5)
CELL = ParagraphStyle("cell", fontName="Helvetica", fontSize=8, leading=9.5)

DIFFICULTY = {"EASY": "Easy", "MEDIUM": "Moderate", "MODERATE": "Moderate", "HARD": "Tough", "TOUGH": "Tough", "DIFFICULT": "Tough"}
CONFIDENCE = {"SURE": "Sure", "FIFTY_FIFTY": "50-50", "GUESS": "Guess"}
RESULT = {"Correct": "#15803D", "Wrong": "#DA2335", "Skipped": "#6B7280"}
EASY_MISSES_SHOWN = 10
PART_SIZE = 25


def _latin(value: Any) -> str:
    """Text the PDF's built-in fonts can print; letters they lack lose their accent, or are left out."""
    out = []
    for ch in unicodedata.normalize("NFKC", str(value or "")).replace("−", "–"):
        try:
            ch.encode("cp1252")
            out.append(ch)
        except UnicodeEncodeError:
            out.append(unicodedata.normalize("NFKD", ch).encode("ascii", "ignore").decode())
    return " ".join("".join(out).split())


def _p(text: Any, style: ParagraphStyle = CELL) -> Paragraph:
    return Paragraph(escape(_latin(text)), style)


def _num(value: float, places: int = 2) -> str:
    text = f"{value:.{places}f}".rstrip("0").rstrip(".")
    return "0" if text in ("-0", "") else text


def _pct(correct: int, attempted: int) -> str:
    return f"{100 * correct / attempted:.0f}%" if attempted else "–"


def _tag(value: Any) -> str:
    """Papers spell the same tag "Static - Basic" and "Static – Basic"; show one spelling."""
    return _latin(value).replace(" - ", " – ")


def _concept(value: Any) -> str:
    """A topic name; some were saved cut off inside a bracket ("Orthodox (Astika"), so drop the open bracket."""
    text = _latin(value)
    if text.count("(") > text.count(")"):
        text = text[: text.rindex("(")].strip() or text
    return text or "–"


def _rows(items: List[Dict[str, Any]], marks: Dict[int, Tuple[float, float]]) -> List[Dict[str, Any]]:
    """The report's questions in the few fields the PDF needs."""
    rows = []
    for i, it in enumerate(items, start=1):
        attempted = bool(it.get("is_attempted", it.get("selected_option_id")))
        correct = attempted and bool(it.get("is_correct"))
        got = float(it.get("marks_awarded") or 0.0)
        try:
            scheme = marks.get(int(it.get("question_id")))
        except (TypeError, ValueError):
            scheme = None
        if scheme:
            # The report rounds each answer to 2 decimals (-0.67); the exact -2/3 keeps the totals right
            exact = awarded(correct, attempted, *scheme)
            got = exact if abs(exact - got) < 0.02 else got
        rows.append({
            "n": it.get("question_number") or i,
            "subject": _latin(it.get("subject")) or "Other",
            "concept": _concept(it.get("core_concept_tag") or it.get("subtopic") or it.get("topic")),
            "difficulty": DIFFICULTY.get(str(it.get("difficulty") or "").upper(), "–"),
            "nature": _tag(it.get("question_nature")),
            "approach": _tag(it.get("question_approach")),
            "confidence": CONFIDENCE.get(str(it.get("confidence_level") or ""), ""),
            "yours": _latin(it.get("user_selected_option")) if attempted else "–",
            "answer": _latin(it.get("correct_option")) or "–",
            "result": "Correct" if correct else "Wrong" if attempted else "Skipped",
            "marks": got,
        })
    return rows


def _count(rows: List[Dict[str, Any]], result: str) -> int:
    return sum(r["result"] == result for r in rows)


def _table(data: List[list], widths: List[float], extra: Optional[list] = None) -> Table:
    table = Table(data, colWidths=widths, repeatRows=1)
    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), NAVY),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONT", (0, 0), (-1, 0), "Helvetica-Bold", 8.5),
        ("FONT", (0, 1), (-1, -1), "Helvetica", 8.5),
        ("GRID", (0, 0), (-1, -1), 0.5, GRID),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        *(extra or []),
    ]))
    return table


def _scorecard(label: str, rows: List[Dict[str, Any]], key: Callable[[Dict[str, Any]], str], order: Optional[List[str]] = None) -> Table:
    groups: Dict[str, List[Dict[str, Any]]] = {}
    for r in rows:
        groups.setdefault(key(r), []).append(r)
    names = [n for n in order if n in groups] if order else sorted(groups, key=lambda n: (n == "Not tagged", -len(groups[n])))
    data: List[list] = [[label, "Questions", "Attempted", "Correct", "Wrong", "Accuracy", "Marks"]]
    for name in names:
        g = groups[name]
        right, wrong = _count(g, "Correct"), _count(g, "Wrong")
        data.append([_p(name), len(g), right + wrong, right, wrong, _pct(right, right + wrong), f"{sum(r['marks'] for r in g) + 0.0:.1f}".replace("-0.0", "0.0")])
    return _table(data, [165, 55, 55, 48, 45, 55, 45])


def _weak_subjects(rows: List[Dict[str, Any]]) -> List[Tuple[str, int, List[str]]]:
    """Up to three subjects with the most wrong answers (lower accuracy first on a tie), with topics to revise."""
    by_subject: Dict[str, List[Dict[str, Any]]] = {}
    for r in rows:
        by_subject.setdefault(r["subject"], []).append(r)
    ranked = []
    for name, g in by_subject.items():
        wrong = [r for r in g if r["result"] == "Wrong"]
        if wrong:
            topics = list(dict.fromkeys(r["concept"] for r in wrong if r["concept"] != "–"))
            ranked.append((-len(wrong), _count(g, "Correct") / (len(wrong) + _count(g, "Correct")), name, topics[:3]))
    return [(name, -wrong, topics) for wrong, _, name, topics in sorted(ranked)[:3]]


def _week(weak: List[str]) -> List[str]:
    """Seven one-line tasks built around the weakest subjects."""
    if not weak:
        days = ["Revise the topics you skipped", "20 mixed PYQs", "Revise your notes", "20 mixed PYQs", "20 PYQs on the subject you skipped most"]
    elif len(weak) == 1:
        a = weak[0]
        days = [f"Read {a} weak topics", f"20 PYQs on {a}", f"Revise your {a} notes", f"20 more PYQs on {a}", "20 mixed PYQs"]
    else:
        a, b = weak[:2]
        days = [f"Read {a} weak topics", f"20 PYQs on {a}", f"Read {b} weak topics", f"20 PYQs on {b}",
                f"Revise {weak[2]} and solve 20 PYQs" if len(weak) > 2 else f"Revise {a} and {b}, then solve 20 mixed PYQs"]
    return days + ["Re-attempt every wrong question" if weak else "Re-attempt every skipped question", "Take one full timed paper"]


def _highlights(rows: List[Dict[str, Any]]) -> List[str]:
    """One or two plain sentences: what went well, and marks that were easy to get."""
    out = []
    by_subject: Dict[str, List[Dict[str, Any]]] = {}
    for r in rows:
        if r["result"] != "Skipped":
            by_subject.setdefault(r["subject"], []).append(r)
    # One lucky answer isn't a strong subject
    strong = [(_count(g, "Correct") / len(g), len(g), name) for name, g in by_subject.items() if len(g) >= 3]
    if strong and max(strong)[0] >= 0.6:
        _, total, name = max(strong)
        out.append(f"<b>Strongest subject:</b> {escape(name)}, with {_count(by_subject[name], 'Correct')} of {total} answers correct.")
    easy = [r for r in rows if r["difficulty"] == "Easy" and r["result"] != "Correct"]
    if easy:
        out.append(f"<b>Easy questions missed:</b> {len(easy)} ({_count(easy, 'Wrong')} wrong, {_count(easy, 'Skipped')} skipped).")
    return out


class _NumberedCanvas(Canvas):
    """Adds "Page 1 of 5", which needs the page count, once every page is drawn."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._pages: List[dict] = []

    def showPage(self):
        self._pages.append(dict(self.__dict__))
        self._startPage()

    def save(self):
        for state in self._pages:
            self.__dict__.update(state)
            self._frame()
            super().showPage()
        super().save()

    def _frame(self):
        width, height = A4
        self.setFont("Helvetica-Bold", 18)
        self.setFillColor(colors.black)
        self.drawString(40, height - 37, "Exam")
        self.setFillColor(RED)
        self.drawString(40 + self.stringWidth("Exam", "Helvetica-Bold", 18), height - 37, "Planner")
        if LOGO.exists():
            self.drawImage(str(LOGO), width - 77, height - 54, width=40, height=40, preserveAspectRatio=True)
        self.setFont("Helvetica", 9)
        self.setFillColor(GREY)
        self.drawString(40, 25, SITE)
        self.drawRightString(width - 40, 25, f"Page {self._pageNumber} of {len(self._pages)}")


def format_report_to_pdf(
    report: Dict[str, Any],
    exam_name: str,
    student_name: str = "",
    taken_on: Optional[datetime] = None,
    marks: Optional[Dict[int, Tuple[float, float]]] = None,
) -> bytes:
    """The report as a PDF. `marks` is (correct, wrong) marks per question id. ValueError without questions."""
    rows = _rows(report.get("part_1_per_question_analysis") or [], marks or {})
    if not rows:
        raise ValueError("This report has no questions yet.")
    scorecard = report.get("part_2_exam_macro_scorecard") or report.get("part_3_aggregated_user_report") or {}
    summary = scorecard.get("score_summary") or {}

    right, wrong, skipped = (_count(rows, r) for r in ("Correct", "Wrong", "Skipped"))
    earned = sum(r["marks"] for r in rows if r["result"] == "Correct")
    score = summary.get("total_score")
    score = float(score) if score is not None else sum(r["marks"] for r in rows)
    lost = max(0.0, earned - score) if wrong else 0.0
    out_of = summary.get("max_score")

    title = _latin(exam_name) or "Test"
    story: list = [_p(f"{title}: Test Report", TITLE)]
    about = [("Name", _latin(student_name)), ("Test taken on", f"{taken_on.day} {taken_on:%b %Y}" if taken_on else "")]
    line = " &nbsp;&nbsp;|&nbsp;&nbsp; ".join(f"<b>{k}:</b> {escape(v)}" for k, v in about if v)
    if line:
        story.append(Paragraph(line, BODY))
    story += [
        Spacer(1, 3),
        _table(
            [["Score", "Accuracy", "Attempted", "Correct", "Wrong", "Skipped"],
             [f"{_num(score)} / {_num(float(out_of))}" if out_of else _num(score), _pct(right, right + wrong),
              f"{right + wrong} / {len(rows)}", right, wrong, skipped]],
            [90, 75, 75, 75, 75, 75],
        ),
        Spacer(1, 9),
    ]
    schemes = {(round(p, 2), round(n, 2)) for p, n in (marks or {}).values()}
    if len(schemes) == 1:
        plus, minus = schemes.pop()
        rule = f"+{_num(plus)} for a correct answer, " + (f"–{_num(minus)} for a wrong one." if minus else "no marks cut for a wrong one.")
        story.append(_p(f"Marking: {rule} Correct answers earned {_num(earned, 1)} marks and negatives took {_num(lost, 1)}.", BODY))
    story += [Paragraph(text, BODY) for text in _highlights(rows)]

    def section(heading: str, *flowables, space: float = 100) -> None:
        # Never leave a heading alone at the foot of a page
        story.extend([CondPageBreak(space), _p(heading, H2), *flowables])

    section("Subject scorecard", _scorecard("Subject", rows, lambda r: r["subject"]))
    if any(r["difficulty"] != "–" for r in rows):
        section("By difficulty", _scorecard("Difficulty", rows, lambda r: r["difficulty"] if r["difficulty"] != "–" else "Not tagged"))
    # Papers from before Nov 2026 don't carry these tags; a table of a few tagged questions would mislead
    for heading, label, field in (("By question type", "Nature", "nature"), ("By approach", "Approach", "approach")):
        if sum(bool(r[field]) for r in rows) * 2 >= len(rows):
            section(heading, _scorecard(label, rows, lambda r, f=field: r[f] or "Not tagged"))
    sure = [r for r in rows if r["confidence"] and r["result"] != "Skipped"]
    if sure:
        section("How sure you were", _p("Only the questions where you marked Sure, 50-50 or Guess.", BODY),
                _scorecard("You marked", sure, lambda r: r["confidence"], list(CONFIDENCE.values())))
    if len(rows) >= 2 * PART_SIZE:
        def part(i: int) -> str:
            return f"Questions {i // PART_SIZE * PART_SIZE + 1} to {min(len(rows), (i // PART_SIZE + 1) * PART_SIZE)}"
        index = {id(r): i for i, r in enumerate(rows)}
        section("From start to finish", _scorecard("Part of the paper", rows, lambda r: part(index[id(r)]), list(dict.fromkeys(map(part, range(len(rows)))))))

    easy = [r for r in rows if r["difficulty"] == "Easy" and r["result"] != "Correct"]
    if easy:
        # Wrong ones first: those cost marks as well
        easy.sort(key=lambda r: r["result"] != "Wrong")
        data = [["Q", "Subject", "Core concept", "Result"]] + [[r["n"], _p(r["subject"]), _p(r["concept"]), r["result"]] for r in easy[:EASY_MISSES_SHOWN]]
        more = len(easy) - EASY_MISSES_SHOWN
        section("Easy marks you missed", _p("These questions are marked Easy. Revise them first." + (f" {more} more are in the question-wise review." if more > 0 else ""), BODY),
                _table(data, [28, 135, 235, 70]))

    weak = _weak_subjects(rows)
    fixes = [
        Paragraph(f"{i}. <b>{escape(name)}</b> ({n} wrong)." + (f" Revise: {escape(', '.join(topics))}." if topics else ""), BODY)
        for i, (name, n, topics) in enumerate(weak, start=1)
    ] or [_p(
        "You didn't answer any question in this test." if not right else
        "No wrong answers in this test." + (" Next, work on the questions you skipped." if skipped else " Well done."), BODY)]
    section("What to fix next", *fixes)
    if weak or skipped:
        section("Next 7 days", _table([["Day", "Task"]] + [[f"Day {i}", _p(t)] for i, t in enumerate(_week([w[0] for w in weak]), start=1)], [60, 408]), space=190)

    review: List[list] = [["Q", "Subject", "Core concept", "Difficulty", "Your answer", "Correct answer", "Result"]]
    shade = []
    for i, r in enumerate(rows, start=1):
        review.append([r["n"], _p(r["subject"]), _p(r["concept"]), r["difficulty"], r["yours"], r["answer"], r["result"]])
        shade.append(("TEXTCOLOR", (6, i), (6, i), colors.HexColor(RESULT[r["result"]])))
    story += [PageBreak(), _p("Question-wise review", H2), _table(review, [26, 96, 138, 50, 62, 78, 48], shade)]

    buffer = io.BytesIO()
    SimpleDocTemplate(
        buffer, pagesize=A4, leftMargin=40, rightMargin=40, topMargin=66, bottomMargin=48,
        title=f"{title}: Test Report", author="ExamPlanner",
    ).build(story, canvasmaker=_NumberedCanvas)
    return buffer.getvalue()
