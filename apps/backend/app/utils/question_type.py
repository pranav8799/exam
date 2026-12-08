"""Question type tag helpers.

A question's type (e.g. "Statement Based", "Match the Following") comes from a
`Type:` tag in the source PDF, or from an admin editing the question. Older code
stored a generic placeholder when neither existed, so these values mean
"no type" and must never be shown or stored as a real type.
"""
from typing import Any, Optional

PLACEHOLDER_QUESTION_TYPES = frozenset(
    {"conceptual reasoning", "extraction stage initialized", "none", "null", ""}
)


def clean_question_type(value: Any) -> Optional[str]:
    """Return the trimmed type, or None if it is missing or a placeholder."""
    if value is None:
        return None
    text = str(value).strip()
    if text.lower() in PLACEHOLDER_QUESTION_TYPES:
        return None
    return text


def resolve_question_type(knowledge_tags_raw: Any, cognitive_skill: Any = None) -> Optional[str]:
    """The question's real type: the authored tag first, then the metadata value."""
    authored = knowledge_tags_raw.get("question_type") if isinstance(knowledge_tags_raw, dict) else None
    return clean_question_type(authored) or clean_question_type(cognitive_skill)
