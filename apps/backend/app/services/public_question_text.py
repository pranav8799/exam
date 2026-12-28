"""Turns stored question and solution text into clean markdown for the public question pages.

Papers come from PDFs, so sentences are cut at the PDF's line ends (sometimes with a blank line) and numbered
statements often sit inside one paragraph. These helpers only re-join and re-split the text: no words change.
"""
import re

from app.pipeline.patterns import TABLE_ROW_PATTERN

# The option-by-option "Reverse Logic" box was removed from the app (the solution covers every option), so it
# is cut here too. Its bullet is sometimes extracted as a lone "u".
_REVERSE_LOGIC = re.compile(r"\s*(?:[◆■▪●•·*#]+|\bu)?\s*Reverse\s+Logic(?:\s+Box)?\b.*\Z", re.IGNORECASE | re.DOTALL)
_OTHER_OPTIONS = re.compile(r"\s*[◆■▪●•·*#]*\s*Why\s+(?:the\s+)?other\s+options\s+are\s+wrong.*\Z", re.IGNORECASE | re.DOTALL)
_TYPE_TAG = re.compile(r"^\s*\[Type:[^\]]*\]\s*$", re.IGNORECASE | re.MULTILINE)
# Section labels of the newer solution layout; "Must Know" and "Exam Tip" often follow a sentence on the same line
_HEADINGS = re.compile(r"(?:^|(?<=[.!?)\]'\"])\s+|\n)(?:\*\*)?(Concept / Background|Question Analysis|Must Know / Related Facts)(?:\*\*)?\s*(?:\n|$)")
_EXAM_TIP = re.compile(r"(?:^|\s+)(?:\*\*)?Exam Tip:(?:\*\*)?\s*")
_ENDS_SENTENCE = re.compile(r"[.!?:;][\"'”’)\]]*$")
_LIST_ITEM = re.compile(r"^(?:\d{1,2}[.)]|[-*+])\s")
_CLOSING_PROMPT = re.compile(
    r"\s+(?=(?:Select the|Choose the|Which (?:of|one|among|statement|pair)|How many of|In how many|What is the correct|"
    r"Codes?\s*:|The correct))"
)


def _paragraphs(text: str) -> list[str]:
    """Blocks of text with the PDF's line cuts removed. Table rows and list items keep their own line."""
    out: list[str] = []
    new_block = True
    for raw in text.replace("\r\n", "\n").split("\n"):
        line = raw.strip()
        if not line:
            new_block = True
            continue
        prev = out[-1] if out else ""
        if TABLE_ROW_PATTERN.match(line):
            if prev and TABLE_ROW_PATTERN.match(prev.rsplit("\n", 1)[-1]):
                out[-1] = f"{prev}\n{line}"
            else:
                out.append(line)
        elif (
            not prev
            or TABLE_ROW_PATTERN.match(prev.rsplit("\n", 1)[-1])
            or prev.startswith("#")
            or line.startswith("#")
            or _LIST_ITEM.match(line)
            or (new_block and _ENDS_SENTENCE.search(prev))
        ):
            out.append(line)
        else:
            out[-1] = f"{prev} {line}"
        new_block = False
    return out


def _split_inline_statements(paragraph: str) -> list[str]:
    """"Consider ...: 1. First 2. Second Which of the above ..." -> intro, "1. First", "2. Second", prompt."""
    if TABLE_ROW_PATTERN.match(paragraph.split("\n", 1)[0]):
        return [paragraph]
    starts: list[int] = []
    pos = 0
    while True:
        m = re.compile(rf"(?:^|(?<=\s)){len(starts) + 1}\.\s+(?=\S)").search(paragraph, pos)
        if not m:
            break
        starts.append(m.start())
        pos = m.end()
    if len(starts) < 2:
        starts = [0] if _LIST_ITEM.match(paragraph) else []
    if not starts:
        return [paragraph]
    cuts = starts + [len(paragraph)]
    parts = [paragraph[: starts[0]].strip()] + [paragraph[a:b].strip() for a, b in zip(cuts, cuts[1:])]
    prompt = _CLOSING_PROMPT.search(parts[-1])
    if prompt:
        parts[-1:] = [parts[-1][: prompt.start()].strip(), parts[-1][prompt.end():].strip()]
    return [p for p in parts if p]


def question_markdown(text: str) -> str:
    return "\n\n".join(part for p in _paragraphs(text or "") for part in _split_inline_statements(p))


def solution_markdown(text: str) -> str:
    """The main solution only: no Reverse Logic box, no extraction tags, section labels as headings."""
    text = _OTHER_OPTIONS.sub("", _REVERSE_LOGIC.sub("", text or ""))
    text = _TYPE_TAG.sub("", text)
    text = _HEADINGS.sub(r"\n\n### \1\n\n", text)
    text = _EXAM_TIP.sub("\n\n### Exam Tip\n\n", text)
    return "\n\n".join(_paragraphs(text))


def plain_text(markdown: str) -> str:
    """One line of plain text, for titles, slugs and length checks."""
    text = re.sub(r"^\s*\|[\s:|-]+\|\s*$", " ", markdown, flags=re.MULTILINE)
    text = re.sub(r"^#+\s+", "", text, flags=re.MULTILINE).replace("|", " ").replace("**", "")
    return re.sub(r"\s+", " ", text).strip()
