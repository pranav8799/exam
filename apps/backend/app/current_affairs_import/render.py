"""Markdown for an extracted item, stored in `current_affairs.content`.

The student page draws PDF items from their structured `data`; this text is what everything else
that reads `content` shows (Bookmarks, the article detail page, notifications, search)."""
from __future__ import annotations

from typing import List


def _bullets(points: List[str]) -> str:
    return "\n".join(f"- {p}" for p in points if p)


def render_markdown(kind: str, item: dict) -> str:
    d = item.get("data") or {}
    parts: List[str] = []
    if item.get("source"):
        parts.append(f"Source: {item['source']}")
    if kind == "prelims":
        if d.get("why_in_news"):
            parts.append(d["why_in_news"])
        if d.get("background"):
            parts.append("#### Background\n\n" + _bullets(d["background"]))
        if d.get("key_facts"):
            parts.append("#### Key Facts\n\n" + _bullets(d["key_facts"]))
    elif kind == "mains":
        if d.get("introduction"):
            parts.append("#### Introduction\n\n" + "\n\n".join(d["introduction"]))
        for sec in d.get("sections") or []:
            lines = []
            for p in sec.get("points") or []:
                lines.append(f"- {p.get('text', '')}")
                lines.extend(f"  - {s}" for s in p.get("sub") or [])
            head = f"#### {sec['heading']}\n\n" if sec.get("heading") else ""
            parts.append(head + "\n".join(lines))
        if d.get("conclusion"):
            parts.append("#### Conclusion\n\n" + "\n\n".join(d["conclusion"]))
        if d.get("practice_questions"):
            qs = []
            for q in d["practice_questions"]:
                extra = ", ".join(x for x in (f"{q['marks']} marks" if q.get("marks") else "", f"{q['words']} words" if q.get("words") else "") if x)
                qs.append(f"{q.get('number') or len(qs) + 1}. {q.get('text', '')}" + (f" ({extra})" if extra else ""))
            parts.append("#### Practice Questions\n\n" + "\n".join(qs))
    elif kind == "one_liner":
        parts.append(f"**Q.** {d.get('question', '')}\n\n**A.** {d.get('answer', '')}")
    return "\n\n".join(p for p in parts if p.strip())
