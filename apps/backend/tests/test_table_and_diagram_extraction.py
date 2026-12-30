"""Tables and diagrams in exam PDFs: kept in place during extraction and attached to the right question."""
import sys
import types
from pathlib import Path

import pytest

from app.pipeline.docling_ocr_extractor import (
    DoclingOcrExtractor,
    detect_page_furniture,
    extract_digital_layout,
    fix_undecoded_bullets,
    rows_to_markdown,
    strip_furniture_from_text,
)
from app.pipeline.regex_question_parser import parse_question_block, split_into_question_blocks

FIXTURE_PDF = Path(__file__).parent / "fixtures" / "match_list_table_and_diagram.pdf"

# Q12 as extracted: a match-the-list table (marker + GFM), a picture marker in Q13, and a
# short-form Reverse Logic Box ("(A) 3 2 4 1 — ... Trap: ...") split across a page break.
MARKDOWN = """
<!-- PAGE_BREAK p=9 -->

Q12. [Subject: Arts & Culture] [Microtheme: Bhakti and Sufi Movements] [Nano Theme: Bhakti
Movement Saints] [Difficulty: Easy]
Match List I with List II and select the correct answer using the code given below the
lists.

<!-- TABLE id=0 -->
| List-I (Disciple) | List-II (Guru) |
|---|---|
| A. Kabir | 1. Guru Nanak Dev |
| B. Amir Khusrau | 2. Swami Ramananda |
| C. Surdas | 3. Nizamuddin Auliya |
| D. Mardana | 4. Vallabhacharya |

Code:
A B C D
(A) 3 2 4 1
(B) 3 2 1 4
(C) 2 3 4 1
(D) 2 3 1 4
Answer: (C)
Solution:
• Kabir — disciple of Swami Ramananda (Varanasi), by tradition.
• Code: A-2, B-3, C-4, D-1.
Reverse Logic Box — why the other options are wrong
(A) 3 2 4 1 — Makes Kabir a disciple of Nizamuddin Auliya and Khusrau of Ramananda — a
straight swap of the two Varanasi/Delhi gurus. Trap: associating Kabir's Muslim background with a
Sufi guru.

<!-- PAGE_BREAK p=10 -->

(B) 3 2 1 4 — Same Kabir–Khusrau swap. Trap: forgetting that Mardana is Nanak's best-known companion.
(D) 2 3 1 4 — Gets Kabir and Khusrau right but swaps Surdas and Mardana.
Q13. [Subject: Geography] [Microtheme: Maps] [Nano Theme: Diagrams] [Difficulty: Easy]
Study the following diagram and answer the question.
<!-- PICTURE id=0 -->
Which shape is drawn inside the rectangle?
(A) Circle
(B) Square
(C) Triangle
(D) Star
Answer: (A)
Solution:
• A red circle is drawn at the centre.
"""

TABLES = [{"id": 0, "page_no": 9, "bbox": [70, 900, 800, 1000], "markdown": "| List-I (Disciple) | ... |"}]
PICTURES = [{"id": 0, "page_no": 10, "bbox": [70, 300, 400, 500]}]


def _records(markdown=MARKDOWN, pictures=PICTURES, tables=TABLES):
    return [parse_question_block(b, pictures=pictures, tables=tables) for b in split_into_question_blocks(markdown)]


def test_match_list_table_stays_in_stem_as_markdown_table():
    q12 = _records()[0]
    assert "<!-- TABLE" not in q12.stem
    # Blank lines around the table so markdown renders it as a table, not as a paragraph
    assert "lists.\n\n| List-I (Disciple) | List-II (Guru) |\n|---|---|\n| A. Kabir | 1. Guru Nanak Dev |" in q12.stem
    assert "| D. Mardana | 4. Vallabhacharya |\n\nCode:\nA B C D" in q12.stem
    # Table rows are neither statements nor options
    assert q12.statement_lines == []
    assert q12.options == {"A": "3 2 4 1", "B": "3 2 1 4", "C": "2 3 4 1", "D": "2 3 1 4"}
    assert q12.answer_label == "C"
    assert [t["id"] for t in q12.tables] == [0]
    assert q12.extraction_issues == []


def test_short_form_reverse_logic_box_across_page_break():
    rl = _records()[0].reverse_logic
    assert set(rl) == {"A", "B", "D"}
    assert rl["A"]["whats_actually_true"].startswith("Makes Kabir a disciple of Nizamuddin Auliya")
    assert rl["A"]["whats_actually_true"].endswith("Varanasi/Delhi gurus.")
    assert rl["A"]["why_tempting"] == "associating Kabir's Muslim background with a Sufi guru."
    assert rl["B"]["why_tempting"] == "forgetting that Mardana is Nanak's best-known companion."
    # No "Trap:" sentence: the whole entry is the explanation
    assert rl["D"] == {"why_tempting": "", "whats_actually_true": "Gets Kabir and Khusrau right but swaps Surdas and Mardana."}


def test_picture_attaches_only_to_the_question_containing_its_marker():
    q12, q13 = _records()
    assert q12.pictures == []
    assert [p["id"] for p in q13.pictures] == [0]
    assert "<!-- PICTURE" not in q13.stem
    assert q13.stem == "Study the following diagram and answer the question.\nWhich shape is drawn inside the rectangle?"
    assert "MISSING_VISUAL_ASSET" not in q13.extraction_issues


def test_question_pointing_at_a_missing_diagram_is_flagged_for_review():
    q13 = _records(pictures=[])[1]
    assert "MISSING_VISUAL_ASSET" in q13.extraction_issues


def test_rows_to_markdown_cleans_cells():
    md = rows_to_markdown([["List-I", "List-II", None], ["A. a|b", "1. wrapped\ncell", ""], [None, None, None]])
    assert md == "| List-I | List-II |\n|---|---|\n| A. a\\|b | 1. wrapped cell |"


def test_running_header_and_page_numbers_are_removed():
    def line(text):
        return {"text": text, "chars": []}

    header = "UPPCS Prelims 2025 · General Studies Paper-I · Solved with Explanations"
    # The same content line opening several pages ("Answer: (A)") is not a header
    pages = [[line(header), line("Answer: (A)"), line(f"Body text {n}"), line(str(n))] for n in (9, 10, 11)]
    pages.append([line(header), line("Q14. [Subject: Polity]"), line("Stem"), line("Answer: (A)"), line("Solution:"), line("More"), line("12")])
    furniture = detect_page_furniture(pages)
    assert furniture == {header.lower()}

    text = f"D. Mardana 4. Vallabhacharya UPSC Planner Mentorship{header}\nCode:\n9\nA B C D"
    cleaned = strip_furniture_from_text(text, [header, "UPSC Planner Mentorship"], ["9"])
    assert "Mentorship" not in cleaned and "Prelims" not in cleaned
    assert cleaned.split("\n")[0].strip() == "D. Mardana 4. Vallabhacharya"
    assert "\n9\n" not in cleaned


def test_digital_pdf_extraction_keeps_table_picture_and_drops_running_header():
    res = DoclingOcrExtractor().extract(FIXTURE_PDF)
    md = res["full_markdown"]
    assert "Mentorship" not in md
    assert len(res["tables"]) == 1 and len(res["pictures"]) == 1
    # Cropped picture bbox is in rendered page-image pixels, inside the page
    pic = res["pictures"][0]
    img_w, img_h = res["page_images"][pic["page_no"]].size
    x0, top, x1, bottom = pic["bbox"]
    assert 0 <= x0 < x1 <= img_w and 0 <= top < bottom <= img_h

    records = {r.question_number: r for r in (parse_question_block(b, res["pictures"], res["tables"]) for b in split_into_question_blocks(md))}
    q12, q13 = records[12], records[13]
    assert "| A. Kabir | 1. Guru Nanak Dev |" in q12.stem and "| D. Mardana | 4. Vallabhacharya |" in q12.stem
    assert q12.answer_label == "C" and len(q12.options) == 4
    assert set(q12.reverse_logic) == {"A", "B", "D"}
    assert len(q13.pictures) == 1 and q12.pictures == []
    assert records[11].pictures == [] and records[11].tables == []


def test_table_continued_on_next_page_has_no_second_header():
    assert rows_to_markdown([["C. Surdas", "3. Nizamuddin Auliya"], ["D. Mardana", "4. Vallabhacharya"]], header=False) == (
        "| C. Surdas | 3. Nizamuddin Auliya |\n| D. Mardana | 4. Vallabhacharya |"
    )


def test_table_split_across_pages_is_one_table_and_one_asset(monkeypatch):
    def line(text, top):
        return {"text": text, "top": top, "bottom": top + 10, "x0": 50, "x1": 500, "chars": []}

    class Table:
        def __init__(self, bbox, rows):
            self.bbox, self.rows = bbox, rows

        def extract(self):
            return self.rows

    class Page:
        def __init__(self, lines, tables):
            self.lines, self.tables, self.images = lines, tables, []

        def extract_text_lines(self, return_chars=True):
            return self.lines

        def find_tables(self):
            return self.tables

    pages = [
        Page([line("Q33. Match List-I with List-II:", 100)],
             [Table((50, 200, 500, 300), [["List-I", "List-II"], ["A. Hutar", "1. Madhya Pradesh"], ["B. Ib River", "2. Chhattisgarh"]])]),
        Page([line("Codes:", 200), line("A B C D", 220)],
             [Table((50, 50, 500, 150), [["C. Tatapani-Ramkola", "3. Odisha"], ["D. Umaria", "4. Jharkhand"]])]),
    ]

    class Pdf:
        def __init__(self, pages):
            self.pages = pages

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

    monkeypatch.setitem(sys.modules, "pdfplumber", types.SimpleNamespace(open=lambda _path: Pdf(pages)))
    md, _, tables = extract_digital_layout("split.pdf", ["", ""])

    table = (
        "| List-I | List-II |\n|---|---|\n| A. Hutar | 1. Madhya Pradesh |\n| B. Ib River | 2. Chhattisgarh |\n"
        "| C. Tatapani-Ramkola | 3. Odisha |\n| D. Umaria | 4. Jharkhand |"
    )
    assert [t["markdown"] for t in tables] == [table]
    q33 = parse_question_block(split_into_question_blocks(md)[0], [], tables)
    assert table in q33.stem and q33.stem.count("|---|") == 1
    assert [t["markdown"] for t in q33.tables] == [table]


def _layout(monkeypatch, *pages):
    """The markdown of pages given as (lines, table rows, first line of the table), 20 points per line and row."""
    class Table:
        def __init__(self, rows, top):
            self.data, self.bbox = rows, (50, top, 500, top + 20 * len(rows))
            self.rows = [types.SimpleNamespace(cells=[(50, top + 20 * i, 350, top + 20 * i + 20), (350, top + 20 * i, 500, top + 20 * i + 20)])
                         for i in range(len(rows))]

        def extract(self):
            return self.data

    read = []
    for texts, rows, at in pages:
        places = list(range(at)) + list(range(at + len(rows), at + len(rows) + len(texts) - at))
        lines = [{"text": t, "top": 20 * p + 5, "bottom": 20 * p + 15, "x0": 50, "x1": 500, "chars": []} for t, p in zip(texts, places)]
        read.append(types.SimpleNamespace(extract_text_lines=lambda return_chars=True, lines=lines: lines, images=[],
                                          find_tables=lambda rows=rows, at=at: [Table(rows, 20 * at)] if rows else []))

    class Pdf:
        pages = read
        __enter__ = lambda self: self
        __exit__ = lambda self, *exc: False

    monkeypatch.setitem(sys.modules, "pdfplumber", types.SimpleNamespace(open=lambda _path: Pdf()))
    md, _, tables = extract_digital_layout("split.pdf", [""] * len(read))
    return md, [t["markdown"] for t in tables]


ROWS = [["List-I", "List-II"], ["(a) Lapse", "1. Curzon"], ["(b) Partition", "2. Clive"], ["(c) Reforms", "3. Bentinck"]]
WHOLE = "| List-I | List-II |\n|---|---|\n| (a) Lapse | 1. Curzon |\n| (b) Partition | 2. Clive |\n| (c) Reforms | 3. Bentinck |"


@pytest.mark.parametrize("cut", [1, 2, 3])
@pytest.mark.parametrize("repeated", [[], ROWS[:1]])
def test_a_table_row_alone_on_a_page_stays_in_its_table(monkeypatch, cut, repeated):
    _, tables = _layout(
        monkeypatch,
        (["Q1. Match:", "12/31/26 page 1/2"], ROWS[:cut], 1),
        (["(A) a-1", "(B) a-2", "12/31/26 page 2/2"], repeated + ROWS[cut:], 0),
    )
    assert tables == [WHOLE]


def test_a_row_alone_with_an_empty_cell_keeps_its_column(monkeypatch):
    _, tables = _layout(monkeypatch, (["Q1. Match:"], ROWS, 1), (["(A) a-1"], [["", "4. Dalhousie"]], 0))
    assert tables == [WHOLE + "\n|  | 4. Dalhousie |"]


def test_a_box_of_one_row_that_continues_no_table_stays_text(monkeypatch):
    md, tables = _layout(monkeypatch, (["Q1. Match:"], ROWS, 1), (["Codes:", "(A) a-1"], [["Tip", "Read both"]], 1))
    assert tables == [WHOLE] and "| Tip" not in md
    md, tables = _layout(monkeypatch, (["Q1. What?"], [["", "Answer: (A)"]], 1), (["More"], [["", "Because"]], 0))
    assert tables == [] and "|" not in md


def test_undecoded_winansi_bullets_become_solution_bullets():
    # ReportLab's Helvetica bullet: pypdf gives DEL, pdfplumber (table pages) gives "(cid:127)"; a bullet
    # wrapped across a page break and a wrapped answer-key note stay one paragraph each
    md = fix_undecoded_bullets(
        "Q16. [Subject: Modern History] [Difficulty: Difficult]\nArrange the events.\n(A) 4, 3, 2, 1\n(B) 4, 1, 2, 3\n"
        "(C) 4, 2, 1, 3\n(D) 2, 4, 1, 3\nAnswer: (B)\nSolution:\n"
        "\x7f Announcement of the Cabinet Mission — 19 February 1946 by PM Attlee in the House of\n\n\n"
        "<!-- PAGE_BREAK p=11 -->\n\n\nCommons.\n"
        "(cid:127) Order: 4 → 1 → 2 → 3.\n"
        "Answer-key note: UPPSC's initial key gave (A) and its final key\ngave (B).\n"
        "Reverse Logic Box — why the other options are wrong\n"
        "(A) 4, 3, 2, 1 — Places the Interim Government second. Trap: none.\n"
        "(C) 4, 2, 1, 3 — Places the announcement first. Trap: same.\n"
        "(D) 2, 4, 1, 3 — Starts with the announcement. Trap: same.\n"
    )
    assert "\x7f" not in md and "(cid:" not in md
    q16 = parse_question_block(split_into_question_blocks(md)[0], [], [])
    assert q16.solution_text.split("\n\n") == [
        "Announcement of the Cabinet Mission — 19 February 1946 by PM Attlee in the House of Commons.",
        "Order: 4 → 1 → 2 → 3.",
        "Answer-key note: UPPSC's initial key gave (A) and its final key gave (B).",
    ]
    assert set(q16.reverse_logic) == {"A", "C", "D"}
