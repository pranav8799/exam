"""Shared first step for the three current-affairs PDF formats: the PDF as a list of styled lines.

The PDFs are generated (they have a text layer), so no OCR is needed. Every line keeps its font size,
weight, colour and position, which the format parsers use to tell titles, section labels,
sub-headings, bullets and wrapped lines apart. Page footers ("Page 3") and the document title are
taken out here; lines from all pages come back as one stream, so an article that runs onto the next
page needs no stitching.
"""
from __future__ import annotations

import io
import re
from collections import Counter
from dataclasses import dataclass, field
from typing import List, Optional, Tuple

import pdfplumber

BULLET_GLYPHS = {"(cid:127)": "•", "▪": "•", "●": "•", "∙": "•"}
SUB_BULLET = "◦"  # ◦
FOOTER_RE = re.compile(r"^Page\s+\d+(\s+of\s+\d+)?$", re.I)
MONTHS = {m: i + 1 for i, m in enumerate(
    ["january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november", "december"]
)}
DOC_TITLE_RE = re.compile(r"^(?P<name>.+?)\s*[·•|\-–]\s*(?P<month>[A-Za-z]+)\s+(?P<year>\d{4})\b")


class ParseError(ValueError):
    """The file cannot be read as the chosen kind of current-affairs PDF. The message is shown to the admin."""


@dataclass
class Line:
    text: str
    size: float
    bold: bool
    color: Tuple[float, ...]
    x0: float
    x1: float
    top: float
    page: int
    first_word_w: float = 0.0

    @property
    def is_red(self) -> bool:
        c = self.color
        return len(c) >= 3 and c[0] > 0.6 and c[1] < 0.4 and c[2] < 0.4

    @property
    def is_white(self) -> bool:
        c = self.color
        return len(c) >= 3 and min(c[:3]) > 0.9


@dataclass
class Table:
    page: int
    top: float
    rows: List[List[str]]


@dataclass
class Document:
    title: str = ""
    lines: List[Line] = field(default_factory=list)
    page_count: int = 0
    right_edge: float = 0.0  # where full-width body lines end; used to tell wrapped lines from paragraph ends
    tables: List["Table"] = field(default_factory=list)

    @property
    def month(self) -> Optional[str]:
        """"October 2026" in the title -> "2026-10"."""
        m = DOC_TITLE_RE.match(self.title or "")
        if not m or m.group("month").lower() not in MONTHS:
            return None
        return f"{m.group('year')}-{MONTHS[m.group('month').lower()]:02d}"

    @property
    def name(self) -> str:
        """"Prelims Facts · October 2026" -> "Prelims Facts"."""
        m = DOC_TITLE_RE.match(self.title or "")
        return (m.group("name") if m else self.title or "").strip()


def clean_text(s: str) -> str:
    for glyph, repl in BULLET_GLYPHS.items():
        s = s.replace(glyph, repl)
    s = s.replace(" ", " ").replace("’", "'").replace("‘", "'")
    return re.sub(r"[ \t]+", " ", s).strip()


def _style(chars) -> Tuple[str, float, Tuple[float, ...]]:
    visible = [c for c in chars if c.get("text", "").strip()]
    if not visible:
        return "", 0.0, ()
    counts = Counter(
        (c.get("fontname", ""), round(float(c.get("size", 0)), 1), tuple(round(float(x), 2) for x in (c.get("non_stroking_color") or ())))
        for c in visible
    )
    return counts.most_common(1)[0][0]


def _first_word_width(chars) -> float:
    """Width of the line's first word. Generated PDFs often have no space characters, so a word ends
    at a space char or at a horizontal gap between two characters."""
    x0 = x1 = None
    for c in chars:
        if not c.get("text", "").strip():
            if x0 is not None:
                break
            continue
        if x0 is None:
            x0 = c["x0"]
        elif c["x0"] - x1 > float(c.get("size", 10)) * 0.15:
            break
        x1 = c["x1"]
    return (x1 - x0) if x0 is not None and x1 is not None else 0.0


def read_pdf(pdf_bytes: bytes, collect_tables: bool = False) -> Document:
    try:
        pdf = pdfplumber.open(io.BytesIO(pdf_bytes))
    except Exception as e:  # pdfminer raises a range of errors for non-PDFs
        raise ParseError("This file could not be opened as a PDF.") from e
    doc = Document()
    with pdf:
        doc.page_count = len(pdf.pages)
        for page_no, page in enumerate(pdf.pages, start=1):
            for raw in page.extract_text_lines(return_chars=True, strip=True):
                text = clean_text(raw.get("text", ""))
                if not text:
                    continue
                font, size, color = _style(raw.get("chars", []))
                line = Line(
                    text=text, size=size, bold="bold" in font.lower(), color=color,
                    x0=float(raw["x0"]), x1=float(raw["x1"]), top=float(raw["top"]), page=page_no,
                    first_word_w=_first_word_width(raw.get("chars", [])),
                )
                if FOOTER_RE.match(text) and size <= 9:
                    continue
                if not doc.title and page_no == 1 and size >= 16:
                    doc.title = text
                    continue
                doc.lines.append(line)
            if collect_tables:
                for t in page.find_tables():
                    rows = [[clean_text((c or "").replace("\n", " ")) for c in row] for row in t.extract()]
                    doc.tables.append(Table(page=page_no, top=float(t.bbox[1]), rows=rows))
    if not doc.lines:
        raise ParseError("No text was found in this PDF. Upload the generated PDF, not a scan or a photo.")
    body = [ln.x1 for ln in doc.lines if 8.5 <= ln.size <= 11 and not ln.bold]
    doc.right_edge = max(body) if body else max(ln.x1 for ln in doc.lines)
    return doc


def join_wrapped(parts: List[str]) -> str:
    """Rejoin a sentence the PDF wrapped over several lines ("Mud-" + "Volcano" -> "Mud-Volcano")."""
    out = ""
    for p in parts:
        p = p.strip()
        if not p:
            continue
        if not out:
            out = p
        elif out.endswith("-") and not out.endswith(" -"):
            out += p
        else:
            out += " " + p
    return out


def starts_new_paragraph(prev: Line, nxt: Line, right_edge: float) -> bool:
    """True when `nxt` begins a new paragraph rather than continuing `prev`: its first word would
    have fitted at the end of `prev`, so the line break was the author's, not the layout's."""
    gap = prev.size * 0.3
    return prev.x1 + gap + nxt.first_word_w < right_edge - 1.0


def paragraphs(lines: List[Line], right_edge: float) -> List[str]:
    paras: List[List[str]] = []
    prev: Optional[Line] = None
    for ln in lines:
        if prev is None or starts_new_paragraph(prev, ln, right_edge):
            paras.append([ln.text])
        else:
            paras[-1].append(ln.text)
        prev = ln
    return [join_wrapped(p) for p in paras if p]


def bullets(lines: List[Line]) -> Tuple[List[dict], List[str]]:
    """Bullet lines -> [{"text", "sub": [...]}]. "•" starts a point, "◦" a sub-point; any other line
    continues the point above it. Returns the points and any text that came before the first bullet."""
    points: List[dict] = []
    loose: List[str] = []
    target: Optional[List[str]] = None  # the text parts the next continuation line belongs to
    for ln in lines:
        t = ln.text
        if t.startswith("•"):
            target = [t.lstrip("•").strip()]
            points.append({"_parts": target, "sub": []})
        elif t.startswith(SUB_BULLET):
            target = [t.lstrip(SUB_BULLET).strip()]
            if not points:
                points.append({"_parts": [], "sub": []})
            points[-1]["sub"].append(target)
        elif target is not None:
            target.append(t)
        else:
            loose.append(t)
    out = [{"text": join_wrapped(p["_parts"]), "sub": [join_wrapped(s) for s in p["sub"]]} for p in points]
    return out, loose
