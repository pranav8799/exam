"""Mains Analysis PDF -> items with an answer framework:

INTRODUCTION and CONCLUSION are paragraphs (the first is usually the instruction, e.g. "Give a balanced
conclusion."); MAIN BODY is a run of bold sub-headings, each with "•" points and "◦" sub-points;
PRACTICE QUESTIONS are "Q1. ... (10 marks, 150 words)".
"""
from __future__ import annotations

import re
from typing import List, Tuple

from app.current_affairs_import.items import split_items
from app.current_affairs_import.reader import Document, Line, bullets, join_wrapped, paragraphs

INTRO, BODY, CONCLUSION, PRACTICE = "INTRODUCTION", "MAIN BODY", "CONCLUSION", "PRACTICE QUESTIONS"
LABELS = [INTRO, BODY, CONCLUSION, PRACTICE]

Q_START = re.compile(r"^Q\s*(\d+)\s*[.):]\s*(.*)$")
Q_MARKS = re.compile(r"\(\s*(\d+)\s*marks?\s*(?:,\s*(\d+)\s*words?)?\s*\)\s*$", re.I)


def _sections(lines: List[Line]) -> Tuple[List[dict], List[str]]:
    """MAIN BODY lines -> [{"heading", "points": [{"text", "sub"}]}]."""
    groups: List[Tuple[str, List[Line]]] = []
    for ln in lines:
        if ln.bold and not ln.text.startswith(("•", "◦")):
            groups.append((ln.text, []))
        else:
            if not groups:
                groups.append(("", []))
            groups[-1][1].append(ln)
    # A sub-heading that wrapped onto a second bold line
    merged: List[Tuple[str, List[Line]]] = []
    for heading, body in groups:
        if merged and not merged[-1][1] and heading:
            merged[-1] = (join_wrapped([merged[-1][0], heading]), body)
        else:
            merged.append((heading, body))
    out, loose_all = [], []
    for heading, body in merged:
        points, loose = bullets(body)
        if loose:
            # Prose under a heading: keep it as points so nothing is lost
            points = [{"text": t, "sub": []} for t in loose] + points
        out.append({"heading": heading, "points": points})
    return out, loose_all


def _questions(lines: List[Line]) -> List[dict]:
    parts: List[List[str]] = []
    nums: List[int] = []
    for ln in lines:
        m = Q_START.match(ln.text)
        if m:
            nums.append(int(m.group(1)))
            parts.append([m.group(2)])
        elif parts:
            parts[-1].append(ln.text)
    out = []
    for num, p in zip(nums, parts):
        text = join_wrapped(p)
        marks = words = None
        mm = Q_MARKS.search(text)
        if mm:
            marks = int(mm.group(1))
            words = int(mm.group(2)) if mm.group(2) else None
            text = text[: mm.start()].rstrip()
        out.append({"number": num, "text": text, "marks": marks, "words": words})
    return out


def parse_mains(doc: Document) -> Tuple[List[dict], List[str]]:
    raw_items, before = split_items(doc, LABELS)
    warnings: List[str] = []
    if before:
        warnings.append(f"Text before the first analysis was skipped: \"{' '.join(before)[:120]}\"")
    out: List[dict] = []
    for n, it in enumerate(raw_items, start=1):
        title = it.title_text or f"Untitled analysis {n}"
        where = f"\"{title}\" (page {it.page})"
        tag = it.tag
        if not tag:
            warnings.append(f"{where}: no Subject › Microtheme › Nano-Theme line, so no PYQs can be linked.")
        intro = paragraphs(it.sections.get(INTRO, []), doc.right_edge)
        sections, _ = _sections(it.sections.get(BODY, []))
        conclusion = paragraphs(it.sections.get(CONCLUSION, []), doc.right_edge)
        practice = _questions(it.sections.get(PRACTICE, []))
        for label, value in ((INTRO, intro), (BODY, sections), (CONCLUSION, conclusion)):
            if not value:
                warnings.append(f"{where}: no {label}.")
        if PRACTICE in it.sections and not practice:
            warnings.append(f"{where}: PRACTICE QUESTIONS found but no \"Q1.\" lines could be read.")
        if it.unlabelled:
            warnings.append(f"{where}: text outside any section was skipped: \"{' '.join(l.text for l in it.unlabelled)[:120]}\"")
        for extra in [s for s in it.sections if s not in LABELS]:
            warnings.append(f"{where}: unknown section \"{extra}\" was skipped.")
        out.append({
            "title": title,
            "gs_paper": tag.gs_paper if tag else None,
            "subject": tag.subject if tag else None,
            "microtheme": tag.microtheme if tag else None,
            "nano_theme": tag.nano_theme if tag else None,
            "source": it.source,
            "data": {"introduction": intro, "sections": sections, "conclusion": conclusion, "practice_questions": practice},
        })
    return out, warnings
