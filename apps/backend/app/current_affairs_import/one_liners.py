"""Mains One-liners PDF -> one item per table row (number, question, answer), grouped by subject.

Each subject is a banner line "Society 5 items" followed by a table "# | QUESTION | ANSWER". The
counts in the banners and in the subtitle ("47 Question–Answer one-liners · 7 subjects") are checked
against what was read.
"""
from __future__ import annotations

import re
from typing import List, Optional, Tuple

from app.current_affairs_import.reader import Document

BANNER_RE = re.compile(r"^(?P<subject>.+?)\s+(?P<n>\d+)\s+items?$", re.I)
SUBTITLE_RE = re.compile(r"^(?P<total>\d+)\s+Question.{1,3}Answer one-liners(?:\s*\S\s*(?P<subjects>\d+)\s+subjects?)?", re.I)


def _is_header_row(row: List[str]) -> bool:
    return len(row) >= 2 and row[1].strip().upper() == "QUESTION"


def parse_one_liners(doc: Document) -> Tuple[List[dict], List[str]]:
    warnings: List[str] = []
    banners = []  # (page, top, subject, expected)
    expected_total: Optional[int] = None
    expected_subjects: Optional[int] = None
    for ln in doc.lines:
        m = BANNER_RE.match(ln.text)
        if m and ln.bold and ln.size >= 10:
            banners.append((ln.page, ln.top, m.group("subject").strip(), int(m.group("n"))))
            continue
        s = SUBTITLE_RE.match(ln.text)
        if s and expected_total is None:
            expected_total = int(s.group("total"))
            expected_subjects = int(s.group("subjects")) if s.group("subjects") else None

    out: List[dict] = []
    per_subject: dict = {}
    subject: Optional[str] = None
    for t in sorted(doc.tables, key=lambda t: (t.page, t.top)):
        above = [b for b in banners if b[0] == t.page and b[1] < t.top]
        if above:
            subject = max(above, key=lambda b: b[1])[2]
        elif subject is None:
            warnings.append(f"A table on page {t.page} has no subject banner above it; its rows are filed under \"General\".")
            subject = "General"
        for row in t.rows:
            if not any(c.strip() for c in row) or _is_header_row(row):
                continue
            cells = [c.strip() for c in row] + ["", "", ""]
            if len(row) >= 3:
                num_s, question, answer = cells[0], cells[1], cells[2]
            else:
                num_s, question, answer = "", cells[0], cells[1]
            if not question or not answer:
                warnings.append(f"Page {t.page}: a row with a missing question or answer was skipped ({' | '.join(c for c in row if c)[:100]}).")
                continue
            number = int(num_s) if num_s.isdigit() else None
            per_subject[subject] = per_subject.get(subject, 0) + 1
            out.append({
                "title": question,
                "gs_paper": None,
                "subject": subject,
                "microtheme": None,
                "nano_theme": None,
                "source": None,
                "data": {"number": number, "question": question, "answer": answer},
            })

    if not doc.tables:
        warnings.append("No question/answer tables were found in this PDF.")
    for _, _, subj, n in banners:
        got = per_subject.get(subj, 0)
        if got != n:
            warnings.append(f"{subj}: the PDF says {n} items but {got} were read.")
    if expected_total is not None and expected_total != len(out):
        warnings.append(f"The PDF says {expected_total} one-liners but {len(out)} were read.")
    if expected_subjects is not None and expected_subjects != len(banners):
        warnings.append(f"The PDF says {expected_subjects} subjects but {len(banners)} subject headings were found.")
    numbers = [i["data"]["number"] for i in out if i["data"]["number"] is not None]
    if numbers:
        missing = sorted(set(range(min(numbers), max(numbers) + 1)) - set(numbers))
        if missing:
            warnings.append(f"Question numbers missing from the PDF: {', '.join(map(str, missing[:20]))}.")
    return out, warnings
