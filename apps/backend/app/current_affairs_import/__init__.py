"""Extraction of the three current-affairs PDF formats (Prelims Facts, Mains Analysis, Mains One-liners).

    result = parse_pdf("prelims", pdf_bytes)
    result.items     # [{"title", "gs_paper", "subject", "microtheme", "nano_theme", "source", "data"}]
    result.warnings  # problems the admin should look at before publishing
    result.month     # "2026-10" from the PDF's title, if it names one

Each format has its own parser on top of one shared line reader (reader.py) and tag-line parser
(tags.py). A PDF whose title names a different format than the one chosen is refused.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional, Tuple

from app.current_affairs_import.mains import parse_mains
from app.current_affairs_import.one_liners import parse_one_liners
from app.current_affairs_import.prelims import parse_prelims
from app.current_affairs_import.reader import Document, ParseError, read_pdf
from app.current_affairs_import.render import render_markdown

__all__ = ["ParseError", "ParseResult", "parse_pdf", "render_markdown", "KIND_LABELS"]

KIND_LABELS = {"prelims": "Prelims Facts", "mains": "Mains Analysis", "one_liner": "Mains One-liners"}

_PARSERS: Dict[str, Callable[[Document], Tuple[List[dict], List[str]]]] = {
    "prelims": parse_prelims,
    "mains": parse_mains,
    "one_liner": parse_one_liners,
}


def _kind_of_title(name: str) -> Optional[str]:
    n = name.lower().replace("–", "-")
    if "one-liner" in n or "one liner" in n or "oneliner" in n:
        return "one_liner"
    if "prelims" in n:
        return "prelims"
    if "mains" in n and "analysis" in n:
        return "mains"
    return None


@dataclass
class ParseResult:
    kind: str
    doc_title: str
    month: Optional[str]
    items: List[dict] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)


def parse_pdf(kind: str, pdf_bytes: bytes) -> ParseResult:
    if kind not in _PARSERS:
        raise ParseError(f"Unknown section \"{kind}\".")
    doc = read_pdf(pdf_bytes, collect_tables=(kind == "one_liner"))
    found = _kind_of_title(doc.name)
    if found and found != kind:
        raise ParseError(
            f"This PDF is titled \"{doc.title}\", which is a {KIND_LABELS[found]} PDF, "
            f"but you chose {KIND_LABELS[kind]}. Pick the matching section and upload it again."
        )
    items, warnings = _PARSERS[kind](doc)
    if not found:
        warnings.insert(0, f"The PDF's title (\"{doc.title or 'none'}\") does not say {KIND_LABELS[kind]}; check that this is the right file.")
    if not items:
        raise ParseError(f"No {KIND_LABELS[kind]} items could be read from this PDF. Check that it uses the usual layout.")
    for it in items:
        it["title"] = it["title"][:255]
        it["content"] = render_markdown(kind, it)
    return ParseResult(kind=kind, doc_title=doc.title, month=doc.month, items=items, warnings=warnings)
