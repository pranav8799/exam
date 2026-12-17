"""Keeps images, HTML, LaTeX and tables out of translation.

Each such block is swapped for a sentinel token before the text goes to the translator, and put back
afterwards, so the translator only sees prose and tokens it must keep.
"""

import re
from typing import Dict, Tuple


class TextProtectionHandler:
    """Protects non-translatable entities (Markdown images, HTML tags, LaTeX math, Markdown tables)
    using sentinel placeholders during translation, and accurately restores them afterwards."""

    # Patterns for entities that MUST NOT be translated or modified
    PATTERNS = [
        # Markdown image syntax: ![alt text](url "optional title")
        re.compile(r"!\[.*?\]\(.*?\)", re.DOTALL),
        # HTML tags: <img ...>, <svg ...>, <div>, etc.
        re.compile(r"<[^>]+>", re.DOTALL),
        # LaTeX display math: $$...$$ or \[...\]
        re.compile(r"\$\$[\s\S]*?\$\$|\\\[[\s\S]*?\\\]", re.DOTALL),
        # LaTeX inline math: $...$ or \(...\)
        re.compile(r"(?<!\$)\$(?!\$)[\s\S]*?(?<!\$)\$(?!\$)|\\\(.*?\\\)", re.DOTALL),
        # Markdown tables: rows starting and ending with '|'
        re.compile(r"(?:^|\n)(\|[^\n]+\|\n\|[-:\s|]+\|\n(?:\|[^\n]+\|\n?)*)", re.MULTILINE),
    ]

    SENTINEL_PREFIX = "___EXAM_BLOCK_"
    SENTINEL_SUFFIX = "___"
    SENTINEL_REGEX = re.compile(r"___EXAM_BLOCK_(\d+)___")

    @classmethod
    def mask(cls, text: str) -> Tuple[str, Dict[str, str]]:
        """Replaces non-translatable blocks with unique sentinel tokens."""
        if not text:
            return text, {}

        store: Dict[str, str] = {}
        masked = text
        counter = 0

        for pattern in cls.PATTERNS:
            def _replace(match):
                nonlocal counter
                token = f"{cls.SENTINEL_PREFIX}{counter}{cls.SENTINEL_SUFFIX}"
                store[token] = match.group(0)
                counter += 1
                return token

            masked = pattern.sub(_replace, masked)

        return masked, store

    @classmethod
    def unmask(cls, text: str, store: Dict[str, str]) -> str:
        """Restores original non-translatable blocks from sentinel tokens."""
        if not text or not store:
            return text

        result = text
        for token, original in store.items():
            result = result.replace(token, original)

        # Catch potential spacing introduced around sentinel tokens by LLM
        def _cleanup(match):
            idx = match.group(1)
            token = f"{cls.SENTINEL_PREFIX}{idx}{cls.SENTINEL_SUFFIX}"
            return store.get(token, match.group(0))

        result = cls.SENTINEL_REGEX.sub(_cleanup, result)
        return result

    # Aliases
    protect_blocks = mask
    restore_blocks = unmask
