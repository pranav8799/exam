"""Prelims Facts PDF -> items with WHY IN NEWS (prose), BACKGROUND and KEY FACTS (bullet points)."""
from __future__ import annotations

from typing import List, Tuple

from app.current_affairs_import.items import split_items
from app.current_affairs_import.reader import Document, bullets, paragraphs

WHY, BACKGROUND, KEY_FACTS = "WHY IN NEWS", "BACKGROUND", "KEY FACTS"
LABELS = [WHY, BACKGROUND, KEY_FACTS]


def _points(lines) -> List[str]:
    pts, loose = bullets(lines)
    return [p["text"] for p in pts if p["text"]] + [t for t in loose if t]


def parse_prelims(doc: Document) -> Tuple[List[dict], List[str]]:
    raw_items, before = split_items(doc, LABELS)
    warnings: List[str] = []
    if before:
        warnings.append(f"Text before the first fact was skipped: \"{' '.join(before)[:120]}\"")
    out: List[dict] = []
    for n, it in enumerate(raw_items, start=1):
        title = it.title_text or f"Untitled fact {n}"
        where = f"\"{title}\" (page {it.page})"
        tag = it.tag
        if not tag:
            warnings.append(f"{where}: no Subject › Microtheme › Nano-Theme line, so no PYQs can be linked.")
        if not it.title:
            warnings.append(f"Fact {n} (page {it.page}) has no title.")
        why = " ".join(paragraphs(it.sections.get(WHY, []), doc.right_edge))
        background = _points(it.sections.get(BACKGROUND, []))
        key_facts = _points(it.sections.get(KEY_FACTS, []))
        if not why:
            warnings.append(f"{where}: no WHY IN NEWS text.")
        if not key_facts:
            warnings.append(f"{where}: no KEY FACTS.")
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
            "data": {"why_in_news": why, "background": background, "key_facts": key_facts},
        })
    return out, warnings
