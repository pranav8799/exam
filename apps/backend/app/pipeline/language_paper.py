"""Reads the Hindi or Marathi version of a paper into the same QuestionRecords as the English one.

The translated paper keeps the English layout ("Q1.", "(A)" ... "(D)"); only its labels are translated
("उत्तर:", "व्याख्या:", "स्पष्टीकरण:"). Those labels are turned back into the English ones at line starts, then
the ordinary question parser does the rest. `check_against_english` compares the result with the
English paper, so mistakes are listed for the reviewer instead of passing silently.
"""
import re
from collections import Counter
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from app.config.logger import setup_logger
from app.pipeline.patterns import HEADER_TAG_KEYS, TABLE_ROW_PATTERN
from app.pipeline.regex_question_parser import QuestionRecord, parse_question_block, split_into_question_blocks
from app.pipeline.rich_format import apply_pdf_formatting, drop_running_lines, strip_markdown
from app.pipeline.rich_pdf_text import RichLine, RichPage, has_devanagari, join_tables, read_rich_pages, table_lines

logger = setup_logger("LanguagePaper")

_DEVANAGARI_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")
_QUESTION = re.compile(r"^(?:प्रश्न(?:\s*(?:क्रमांक|संख्या|क्र\.?))?|प्र\.?)\s*([0-9०-९]{1,3})\s*[.:)\-–]\s*")
_LATIN_QUESTION = re.compile(r"^Q\s*\.?\s*([०-९]{1,3})\s*[.:)\-–]\s*")
_LABELS = (
    (re.compile(r"^(?:(?:योग्य|बरोबर|अचूक|सही)\s+)?(?:उत्तर|उत्तरे)\s*[:：\-–]\s*"), "Answer: "),
    (re.compile(r"^(?:(?:सविस्तर|विस्तृत)\s+)?(?:स्पष्टीकरण|व्याख्या|समाधान|हल|उकल)\s*(?:[:：]\s*|$)"), "Solution: "),
    (re.compile(r"^(?:सामान्य|आम)\s+(?:चूक|चुका|गलती|गलतियाँ|त्रुटि)\s*[:：]\s*"), "Common Mistake: "),
    (re.compile(r"^(?:रिव्हर्स|रिवर्स)\s+लॉजिक(?:\s+बॉक्स)?.*$"), "Reverse Logic Box"),
)
# Option letters a translator may have replaced; only used in a question without (A)-(D)
_OPTION_LETTERS = ("अबकड", "अबसद", "कखगघ", ("ए", "बी", "सी", "डी"))
_HEADER_TAG = re.compile(r"\s*\[[^\[\]]{1,200}\]")
# Header tags closing a text: "[Subject: ...] [Microtheme: ...] ...". Papers that print this line above "Q10."
# leave it at the end of question 9, often bold and wrapped over several lines.
_TAGS_START = re.compile(rf"(?:^|\s)[\s*]*\[\s*(?:{HEADER_TAG_KEYS})\s*:", re.IGNORECASE)
_ONLY_TAGS = re.compile(rf"(?:\s*\[\s*(?:{HEADER_TAG_KEYS})\s*:[^\[\]]*\]){{2,}}\s*", re.IGNORECASE)
_FOREIGN = re.compile(r"[\u0180-\u02af\u0370-\u03ff\u0400-\u04ff\ue000-\uf8ff]")
_NUMBER = re.compile(r"\d+")
# Very common words of one language that the other does not use, to notice a PDF in the wrong slot
_COMMON_WORDS = {
    "Hindi": {"है", "हैं", "और", "में", "का", "की", "के", "को", "नहीं", "था", "थे"},
    "Marathi": {"आहे", "आहेत", "आणि", "मध्ये", "नाही", "किंवा", "होते", "होती", "होता", "यांनी", "येथे"},
}


class LanguagePaperError(ValueError):
    """The PDF cannot be used as this paper's translation. The message is shown to the admin."""


@dataclass
class LanguagePaper:
    records: List[QuestionRecord] = field(default_factory=list)
    kept_plain: List[int] = field(default_factory=list)


def _replace_start(line: RichLine, length: int, replacement: str) -> RichLine:
    """The line with its first `length` characters replaced; letters keep their bold and position."""
    bold = line.bold[0] if line.bold else False
    return RichLine(
        replacement + line.text[length:], [bold] * len(replacement) + line.bold[length:],
        [line.x0] * len(replacement) + line.xs[length:], line.y, line.size, line.bullet,
    )


def _english_labels(line: RichLine) -> RichLine:
    if line.bullet:
        return line
    for pattern in (_QUESTION, _LATIN_QUESTION):
        m = pattern.match(line.text)
        if m:
            return _replace_start(line, m.end(), f"Q{int(m.group(1).translate(_DEVANAGARI_DIGITS))}. ")
    for pattern, label in _LABELS:
        m = pattern.match(line.text)
        if m:
            return _replace_start(line, m.end(), label)
    return line


def _latin_option_letters(lines: List[RichLine]) -> None:
    """(अ) (ब) (क) (ड) and the like become (A)-(D) in a question that has no Latin option letters."""
    limit = next((i for i, l in enumerate(lines) if l.text.startswith("Answer: ")), len(lines))
    if any(re.match(r"^[(\[]?A[)\].]", l.text) for l in lines[:limit]):
        return
    for scheme in _OPTION_LETTERS:
        found: Dict[str, Any] = {}
        for i, line in enumerate(lines[:limit]):
            for letter, native in zip("ABCD", scheme):
                m = re.match(rf"^[(\[]?{native}[)\].]\s*", line.text)
                if m:
                    found[letter] = (i, m.end())
        if len(found) < 4 or sorted(found, key=lambda k: found[k][0]) != list("ABCD"):
            continue
        for letter, (i, end) in found.items():
            lines[i] = _replace_start(lines[i], end, f"({letter}) ")
        if limit < len(lines):
            answer = lines[limit]
            for letter, native in zip("ABCD", scheme):
                m = re.match(rf"^Answer: [(\[]?{native}(?:[)\].]\s*|$)", answer.text)
                if m:
                    lines[limit] = _replace_start(answer, m.end(), f"Answer: ({letter}) ")
                    break
        return


def table_rows(text: str) -> int:
    return sum(1 for line in (text or "").split("\n") if TABLE_ROW_PATTERN.match(line))


def _with_whole_tables(pages: List[RichPage]) -> List[RichPage]:
    """Tables cut by a page break in one piece, on the page where they start.

    Nothing may stand between the pieces. A single row no table continues goes back to its plain lines.
    """
    pages = [RichPage(p.number, p.height, list(p.lines)) for p in pages]
    last: Optional[RichPage] = None  # the page before that still has lines
    for page in pages:
        grid = page.lines[0].grid if page.lines else None
        if last and grid and last.lines[-1].grid:
            start = next(l for l in last.lines if l.grid is last.lines[-1].grid)
            joined = join_tables(start.grid, grid)
            if joined:
                last.lines = [l for l in last.lines if l.grid is not start.grid]
                last.lines += table_lines(joined, start.x0, start.y, start.size)
                page.lines = [l for l in page.lines if l.grid is not grid]
        if page.lines:
            last = page
    for page in pages:
        lines: List[RichLine] = []
        for i, line in enumerate(page.lines):
            if line.grid is None or not line.grid.loose:
                lines.append(line)
            elif i == 0 or page.lines[i - 1].grid is not line.grid:
                lines += line.grid.loose
        page.lines = lines
    return pages


def _prepare_pages(pages: List[RichPage]) -> List[RichPage]:
    prepared = [RichPage(p.number, p.height, [_english_labels(l) for l in p.lines])
                for p in _with_whole_tables(drop_running_lines(pages))]
    # Option letters are settled per question, which may run over a page break
    flat = [(page, i) for page in prepared for i in range(len(page.lines))]
    starts = [n for n, (page, i) in enumerate(flat) if re.match(r"^Q\s*\d+\s*[.:\-]", page.lines[i].text)]
    for n, start in enumerate(starts):
        places = flat[start:starts[n + 1] if n + 1 < len(starts) else len(flat)]
        lines = [page.lines[i] for page, i in places]
        _latin_option_letters(lines)
        for (page, i), line in zip(places, lines):
            page.lines[i] = line
    return prepared


def _markdown(pages: List[RichPage]) -> str:
    parts = []
    for page in pages:
        parts.append(f"<!-- PAGE_BREAK p={page.number} -->")
        parts += [("• " if l.bullet else "") + l.text for l in page.lines]
    return "\n".join(parts)


def without_trailing_tags(text: str) -> str:
    """The text without a run of header tags at its very end; tags anywhere else are left alone."""
    for start in _TAGS_START.finditer(text or ""):
        # Joined up first: a line may end inside a tag, even inside its name ("[Core" / "Concept: ...]")
        if _ONLY_TAGS.fullmatch(" ".join(text[start.start():].replace("*", "").split())):
            return text[:start.start()].rstrip()
    return text


def _without_header_tags(block: Dict[str, Any]) -> Dict[str, Any]:
    """Drops "[Subject: ...]" tags after the question number: the English paper already supplied them."""
    m = re.match(r"(Q\s*\d+\s*[.:\-]?)", block["clean_text"])
    if not m:
        return block
    rest = block["clean_text"][m.end():]
    while tag := _HEADER_TAG.match(rest):
        rest = rest[tag.end():]
    return {**block, "clean_text": f"{m.group(1)}\n{rest.strip()}", "header_line": m.group(1)}


def read_language_paper(pdf_path: str, language_name: str) -> LanguagePaper:
    pages = read_rich_pages(pdf_path, tables=True)
    text = "\n".join(l.text for p in pages for l in p.lines)
    if len(text.strip()) < 200:
        raise LanguagePaperError(
            "This PDF has no readable text (it looks like a scan or pictures). "
            f"Create the {language_name} PDF by printing the page to PDF, so its text can be selected."
        )
    if not has_devanagari(text, share=0.2):
        raise LanguagePaperError(f"This PDF is not in {language_name}: almost no Devanagari text was found in it.")
    words = Counter(re.findall(r"[\u0900-\u0963]+", text))
    counts = {name: sum(words[w] for w in common) for name, common in _COMMON_WORDS.items()}
    other = max((name for name in counts if name != language_name), key=counts.get)
    if language_name in counts and counts[other] >= 10 and counts[other] > 3 * counts[language_name]:
        raise LanguagePaperError(f"This PDF is in {other}, not {language_name}. Upload it as the {other} PDF.")
    broken = sum(1 for ch in text if ch == "\ufffd" or _FOREIGN.match(ch) or (ord(ch) < 32 and ch != "\n"))
    if broken > max(20, 0.01 * len(text)):
        raise LanguagePaperError(
            f"The {language_name} letters in this PDF cannot be read correctly ({broken} damaged characters). "
            "Open the document in Chrome and use Print, Save as PDF, then upload that file."
        )

    pages = _prepare_pages(pages)
    blocks = split_into_question_blocks(_markdown(pages))
    records = [parse_question_block(_without_header_tags(b)) for b in blocks]
    records = [r for r in records if r.stem or r.options]
    if not records:
        raise LanguagePaperError(
            "No questions were found. Each question must start with 'Q1.', 'Q2.' and so on, as in the English paper."
        )
    formatting = apply_pdf_formatting(records, pages)
    logger.info(f"{language_name} paper: {len(records)} questions read, "
                f"formatting kept on {len(formatting['formatted'])}, plain on {len(formatting['kept_plain'])}.")
    # After the formatting, which compares the solution with the PDF's own letters
    for rec in records:
        rec.solution_text = without_trailing_tags(rec.solution_text)
        rec.common_mistake = without_trailing_tags(rec.common_mistake)
        rec.options = {label: without_trailing_tags(text) for label, text in rec.options.items()}
    return LanguagePaper(records, formatting["kept_plain"])


@dataclass
class EnglishQuestion:
    """What the English paper has for one question, for comparing."""
    number: int
    stem: str
    options: Dict[str, str]
    answer: str
    solution: str


def _numbers(text: str) -> List[str]:
    return sorted(_NUMBER.findall(re.sub(r"(?<=\d),(?=\d)", "", strip_markdown(text)).translate(_DEVANAGARI_DIGITS)))


def _bullet_count(text: str) -> int:
    return len(re.findall(r"(?m)^\s*[-•]\s", text or ""))


# How check_against_english() words a lost table or row
TABLE_ISSUES = tuple(f"The {start}" for start in (
    "question has a table", "explanation has a table", "table in the question", "table in the explanation"))


def check_against_english(records: List[QuestionRecord], english: Dict[int, EnglishQuestion]) -> Dict[int, List[Dict[str, str]]]:
    """Problems per question number: [{"level": "error" | "check", "message": ...}].

    "error": something is missing or contradicts the English. "check": worth a look (a number differs).
    """
    issues: Dict[int, List[Dict[str, str]]] = {}

    def add(number: int, level: str, message: str) -> None:
        issues.setdefault(number, []).append({"level": level, "message": message})

    seen: set = set()
    for rec in records:
        n = rec.question_number
        if n in seen:
            add(n, "error", "This question number appears more than once in the PDF.")
            continue
        seen.add(n)
        source = english.get(n)
        if source is None:
            add(n, "error", "The English paper has no question with this number; it was not saved.")
            continue
        if not rec.stem:
            add(n, "error", "The question text is missing.")
        elif not has_devanagari(rec.stem, 0.2):
            add(n, "check", "The question text is not translated.")
        for label in sorted(source.options):
            if source.options[label] and not rec.options.get(label):
                add(n, "error", f"Option {label} is missing.")
        if source.answer and rec.answer_label and rec.answer_label != source.answer:
            add(n, "error", f"The answer is {rec.answer_label} here but {source.answer} in English.")
        elif source.answer and not rec.answer_label:
            add(n, "check", "No answer line was found (the English answer is used).")
        if source.solution and not rec.solution_text:
            add(n, "error", "The explanation is missing.")
        text = " ".join([rec.stem, *rec.options.values(), rec.solution_text])
        if "\ufffd" in text or _FOREIGN.search(text):
            add(n, "error", "Some letters could not be read; they show as \ufffd.")
        for name, mine, theirs in [("question", rec.stem, source.stem)] + [
            (f"option {l}", rec.options.get(l, ""), source.options[l]) for l in sorted(source.options)
        ]:
            if mine and theirs and _numbers(mine) != _numbers(theirs):
                add(n, "check", f"Numbers in the {name} differ from the English.")
        for name, mine, theirs in (("question", rec.stem, source.stem), ("explanation", rec.solution_text, source.solution)):
            rows, expected = table_rows(mine), table_rows(theirs)
            if mine and expected and not rows:
                add(n, "check", f"The {name} has a table in English; here it is plain lines.")
            elif mine and expected and rows != expected:
                add(n, "check", f"The table in the {name} has {max(rows - 2, 0)} rows under its header; the English has {expected - 2}.")
        ours, wanted = _bullet_count(rec.solution_text), _bullet_count(source.solution)
        if wanted and abs(ours - wanted) > 1:
            add(n, "check", f"The explanation has {ours} points; the English has {wanted}.")
    for n in sorted(set(english) - seen):
        add(n, "error", "This question is missing from the PDF.")
    return issues
