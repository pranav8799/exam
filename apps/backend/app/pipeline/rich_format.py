"""Puts the PDF's bold text, headings and bullets back on parsed questions, as markdown.

The question parser works on plain text. Afterwards each question's lines are looked up again in the
PDF (`rich_pdf_text.py`) and its solution is written as markdown: "- " bullets, headings as bold
paragraphs, bold words as "**...**". Only formatting is added: when the PDF's letters differ from the
parsed text in any way, the parsed text is kept as it is.
"""
import re
import unicodedata
from collections import Counter
from typing import Dict, List, Optional, Tuple

from app.pipeline.patterns import (
    COMMON_MISTAKE_HEADER_PATTERN,
    Q_HEADER_PATTERN,
    REVERSE_LOGIC_HEADER_PATTERN,
    SOLUTION_HEADER_PATTERN,
    clean_correct_option_text,
)
from app.pipeline.rich_pdf_text import RichLine, RichPage

_DASH_BULLET = re.compile(r"^[-–—*]\s+")
_MARKDOWN_BULLET = re.compile(r"(?m)^[ \t]*[-*+][ \t]+")


def strip_markdown(text: Optional[str]) -> str:
    """Solution text without its bold marks and bullets: for search vectors and text matching."""
    return _MARKDOWN_BULLET.sub("", (text or "").replace("**", ""))


def correct_option_markdown(solution: Optional[str]) -> str:
    """The solution up to its option-by-option part, without a "**" or bullet left open by the cut."""
    text = clean_correct_option_text(solution or "")
    if text.count("**") % 2:
        text = re.sub(r"\*\*(?!.*\*\*)", "", text, flags=re.DOTALL)
    return re.sub(r"\n[ \t]*[-*]?[ \t]*$", "", text).strip()


def _letters(text: str) -> str:
    return re.sub(r"\s+", "", text or "")


def _is_punctuation(ch: str) -> bool:
    return bool(ch) and unicodedata.category(ch)[0] in "PS"


def bold_markdown(text: str, bold: List[bool]) -> str:
    """`text` with "**" around its bold parts, placed where markdown accepts them."""
    spans: List[List[int]] = []
    for i, ch in enumerate(text):
        if ch.isspace() or not bold[i]:
            continue
        if spans and not text[spans[-1][1]:i].strip():  # only spaces since the last bold letter
            spans[-1][1] = i + 1
        else:
            spans.append([i, i + 1])

    out, pos = [], 0
    for start, end in spans:
        # Markdown ignores "**" that opens before punctuation right after a letter, or closes after
        # punctuation right before one: leave that punctuation outside the bold part
        while start < end and _is_punctuation(text[start]) and start > 0 and not (
            text[start - 1].isspace() or _is_punctuation(text[start - 1])
        ):
            start += 1
        while start < end and _is_punctuation(text[end - 1]) and end < len(text) and not (
            text[end].isspace() or _is_punctuation(text[end])
        ):
            end -= 1
        inner = text[start:end]
        if not any(c.isalnum() for c in inner):
            continue
        out += [text[pos:start], "**", inner, "**"]
        pos = end
    return "".join(out) + text[pos:]


def _all_bold(line: RichLine) -> bool:
    return all(b for ch, b in zip(line.text, line.bold) if not ch.isspace())


class _Paragraph:
    def __init__(self, line: RichLine, bullet: bool):
        self.bullet, self.x0, self.all_bold, self.table = bullet, line.x0, _all_bold(line), line.table
        self.text, self.bold = "", []
        self.add(line)

    def add(self, line: RichLine) -> None:
        if self.text:
            self.text += " "
            self.bold.append(False)
        self.text += line.text
        self.bold += line.bold


def format_lines(lines: List[RichLine]) -> str:
    """Solution lines as markdown paragraphs, with the PDF's word wrap removed."""
    paragraphs: List[_Paragraph] = []
    previous: Optional[RichLine] = None
    for line in lines:
        if line.table:
            if paragraphs and paragraphs[-1].table:
                paragraphs[-1].text += "\n" + line.text
            else:
                paragraphs.append(_Paragraph(line, False))
            previous = line
            continue
        bullet = line.bullet
        dash = _DASH_BULLET.match(line.text)
        if dash and not bullet:
            cut = dash.end()
            line = RichLine(line.text[cut:], line.bold[cut:], line.xs[cut:], line.y, line.size, True)
            bullet = True
        current = paragraphs[-1] if paragraphs else None
        starts = current is None or bullet or current.table
        if not starts:
            gap = previous.y - line.y if previous.y > line.y else 0  # a new page starts higher up
            starts = (
                line.x0 < current.x0 - 0.5 * line.size  # back at the margin: the bullet has ended
                or gap > 2.2 * line.size
                or (not current.bullet and (_all_bold(line) or current.all_bold))  # headings stand alone
                or (not current.bullet and line.bold[0] and not previous.bold[-1]
                    and re.search(r"[.!?।:]\s*$", previous.text) is not None)  # "Exam Tip: ..."
            )
        if starts:
            paragraphs.append(_Paragraph(line, bullet))
        else:
            current.add(line)
        previous = line

    out = ""
    for i, p in enumerate(paragraphs):
        if i:
            out += "\n" if p.bullet and paragraphs[i - 1].bullet else "\n\n"
        out += p.text if p.table else ("- " if p.bullet else "") + bold_markdown(p.text, p.bold)
    return out


def drop_running_lines(pages: List[RichPage]) -> List[RichPage]:
    """Leaves out page headers, footers and page numbers: the same first or last line on most pages.

    Chrome prints two of them (the date and the address), so the lines next to a dropped one are looked at too.
    """
    def key(line: RichLine) -> str:
        return re.sub(r"\d+", "#", line.text.strip())

    for _ in range(3):
        edges: Counter = Counter()
        for page in pages:
            edges.update({key(l) for l in page.lines[:1] + page.lines[-1:]})
        running = {k for k, n in edges.items() if n >= 3 and n > len(pages) / 2}
        if not running:
            break
        kept = []
        for page in pages:
            lines = list(page.lines)
            while lines and key(lines[0]) in running:
                lines.pop(0)
            while lines and key(lines[-1]) in running:
                lines.pop()
            kept.append(RichPage(page.number, page.height, lines))
        pages = kept
    return pages


def question_lines(pages: List[RichPage]) -> Dict[int, List[RichLine]]:
    """Each question's lines, from its "Q<N>." header to the next one."""
    out: Dict[int, List[RichLine]] = {}
    current: Optional[List[RichLine]] = None
    for page in pages:
        for line in page.lines:
            header = Q_HEADER_PATTERN.match(line.text)
            if header and re.match(r"(?i)^\s*Q\s*\d+\s*[.:\-]", line.text):
                current = out.setdefault(int(header.group(1)), [])
            if current is not None:
                current.append(line)
    return out


def _solution_lines(lines: List[RichLine]) -> List[RichLine]:
    body: List[RichLine] = []
    started = False
    for line in lines:
        if not started:
            m = SOLUTION_HEADER_PATTERN.match(line.text)
            if m:
                started = True
                if m.group(1).strip():
                    cut = m.start(1)
                    body.append(RichLine(line.text[cut:], line.bold[cut:], line.xs[cut:], line.y, line.size))
            continue
        if COMMON_MISTAKE_HEADER_PATTERN.match(line.text) or REVERSE_LOGIC_HEADER_PATTERN.match(line.text):
            break
        body.append(line)
    return body


def _mark_partly_bold(text: str, stream: str, flags: List[bool], start: int) -> Tuple[str, int]:
    """`text` with its bold words marked, found in the question's letters from `start` on.

    Text that is bold throughout stays plain: the app already sets stems and options apart.
    """
    wanted = _letters(text)
    at = stream.find(wanted, start) if wanted else -1
    if at < 0:
        return text, start
    found = flags[at:at + len(wanted)]
    end = at + len(wanted)
    if all(found) or not any(found) or "|" in text:
        return text, end
    it = iter(found)
    return bold_markdown(text, [False if ch.isspace() else next(it) for ch in text]), end


def apply_pdf_formatting(records: list, pages: List[RichPage]) -> Dict[str, List[int]]:
    """Adds the PDF's formatting to parsed QuestionRecords in place.

    Returns {"formatted": [...], "kept_plain": [...]}: question numbers whose solution was rewritten as
    markdown, and those left as parsed because the PDF's letters did not match.
    """
    by_question = question_lines(drop_running_lines(pages))
    result: Dict[str, List[int]] = {"formatted": [], "kept_plain": []}
    for rec in records:
        lines = by_question.get(rec.question_number)
        if not lines:
            if rec.solution_text:
                result["kept_plain"].append(rec.question_number)
            continue

        stream, flags = "", []
        for line in lines:
            for ch, bold in zip(line.text, line.bold):
                if not ch.isspace():
                    stream += ch
                    flags.append(bold)
        rec.stem, position = _mark_partly_bold(rec.stem, stream, flags, 0)
        for label in sorted(rec.options):
            rec.options[label], position = _mark_partly_bold(rec.options[label], stream, flags, position)

        if not rec.solution_text:
            continue
        markdown = format_lines(_solution_lines(lines))
        if markdown and _letters(strip_markdown(markdown)) == _letters(strip_markdown(rec.solution_text)):
            rec.solution_text = markdown
            result["formatted"].append(rec.question_number)
        else:
            result["kept_plain"].append(rec.question_number)
    return result
