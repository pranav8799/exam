"""The tag line above every Prelims Facts and Mains Analysis item:

    GS1 · Subject: Art & Culture › Microtheme: Historical Sites › Nano-Theme: UNESCO World Heritage Sites — Monuments
    Source: UNESCO (Permanent Delegation of India)

Subject / Microtheme / Nano-Theme are the PYQ bank's Subject / Topic / Subtopic names.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Optional

_SEP = r"\s*[›>»|]\s*"
TAG_RE = re.compile(
    r"^(?:(?P<gs>GS\s*\d)\s*[·•.\-|]\s*)?"
    r"Subject:\s*(?P<subject>.+?)" + _SEP +
    r"Micro[\s-]?theme:\s*(?P<micro>.+?)" + _SEP +
    r"Nano[\s-]?theme:\s*(?P<nano>.+?)\s*$",
    re.I,
)
TAG_START_RE = re.compile(r"^(GS\s*\d\s*[·•.\-|]\s*)?Subject:", re.I)
SOURCE_RE = re.compile(r"^Source:\s*(?P<source>.*)$", re.I)


@dataclass
class Tag:
    gs_paper: Optional[str]
    subject: str
    microtheme: str
    nano_theme: str


def parse_tag(text: str) -> Optional[Tag]:
    m = TAG_RE.match(text.strip())
    if not m:
        return None
    gs = re.sub(r"\s+", "", m.group("gs")).upper() if m.group("gs") else None
    return Tag(gs_paper=gs, subject=m.group("subject").strip(), microtheme=m.group("micro").strip(), nano_theme=m.group("nano").strip())


def is_tag_start(text: str) -> bool:
    return bool(TAG_START_RE.match(text.strip()))
