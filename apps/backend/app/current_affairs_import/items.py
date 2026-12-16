"""Splitting the line stream of a Prelims Facts or Mains Analysis PDF into its items.

Each item is: tag line (may wrap), "Source:" line (may wrap), title (large bold), then sections
headed by small bold labels in capitals (WHY IN NEWS, INTRODUCTION, ...).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional

from app.current_affairs_import.reader import Document, Line, join_wrapped
from app.current_affairs_import.tags import SOURCE_RE, Tag, is_tag_start, parse_tag


@dataclass
class RawItem:
    tag_text: List[str] = field(default_factory=list)
    source_text: List[str] = field(default_factory=list)
    title: List[str] = field(default_factory=list)
    # label -> lines, in the order the labels appear
    sections: Dict[str, List[Line]] = field(default_factory=dict)
    unlabelled: List[Line] = field(default_factory=list)
    page: int = 0

    @property
    def tag(self) -> Optional[Tag]:
        return parse_tag(join_wrapped(self.tag_text)) if self.tag_text else None

    @property
    def source(self) -> Optional[str]:
        if not self.source_text:
            return None
        m = SOURCE_RE.match(join_wrapped(self.source_text))
        return (m.group("source").strip() or None) if m else None

    @property
    def title_text(self) -> str:
        return join_wrapped(self.title)


def _body_size(doc: Document) -> float:
    sizes = [round(ln.size, 1) for ln in doc.lines if not ln.bold]
    return max(set(sizes), key=sizes.count) if sizes else 10.0


def split_items(doc: Document, labels: List[str]) -> tuple[List[RawItem], List[str]]:
    """Returns the items and the text found before the first one (to report as a warning)."""
    body = _body_size(doc)
    label_set = {lab.upper() for lab in labels}
    items: List[RawItem] = []
    before: List[str] = []
    cur: Optional[RawItem] = None
    state = "none"  # tag | source | title | section
    section: Optional[str] = None

    def new_item(page: int) -> RawItem:
        it = RawItem(page=page)
        items.append(it)
        return it

    for ln in doc.lines:
        text = ln.text
        is_title = ln.bold and ln.size >= body + 1.5
        is_label = ln.bold and text.upper() == text and text.upper() in label_set

        if is_tag_start(text) and ln.size < body:
            cur, state, section = new_item(ln.page), "tag", None
            cur.tag_text.append(text)
            continue
        if cur is not None and state == "tag" and ln.size < body and not SOURCE_RE.match(text):
            cur.tag_text.append(text)  # tag line wrapped
            continue
        if cur is not None and state in ("tag", "source") and SOURCE_RE.match(text):
            state = "source"
            cur.source_text.append(text)
            continue
        if cur is not None and state == "source" and ln.size < body and not is_title:
            cur.source_text.append(text)  # source wrapped
            continue
        if is_title:
            if cur is None or (cur.title and state != "title"):
                cur = new_item(ln.page)  # an item without a tag line
            state = "title"
            cur.title.append(text)
            continue
        if is_label and cur is not None:
            state, section = "section", text.upper()
            cur.sections.setdefault(section, [])
            continue
        if cur is None:
            before.append(text)
        elif section is None:
            cur.unlabelled.append(ln)
        else:
            cur.sections[section].append(ln)
    return items, before
