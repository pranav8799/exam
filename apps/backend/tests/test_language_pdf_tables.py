"""Tables in Hindi and Marathi PDFs: kept when the paper is read, and put back in papers imported before."""
import pytest

from app.db.models.enums import LanguageCode as L
from app.pipeline.language_paper import EnglishQuestion, check_against_english, read_language_paper
from app.pipeline.rich_format import drop_running_lines, format_lines
from app.pipeline.rich_pdf_text import RichPage, _build_lines, _Char, _take_tables, _without_lone_rows
from app.pipeline import language_paper
from app.scripts import repair_language_tables as script
from app.services import language_pdf_service as service
from tests.test_language_pdf_import import (  # noqa: F401  (exam_id and pdf are fixtures)
    _import, _line, _question, _session, _texts, exam_id, pdf,
)

HEIGHT = 800.0
ROWS = [("सूची १", "", "सूची २", ""), ("A.", "चैत्य", "१.", "अमरावती"), ("B.", "स्तूप", "२.", "कार्ले")]
TABLE = "| सूची १ |  | सूची २ |  |\n|---|---|---|---|\n| A. | चैत्य | १. | अमरावती |\n| B. | स्तूप | २. | कार्ले |"
COLUMNS = (50.0, 80.0, 250.0, 280.0, 450.0)


def _chars(text, x, top):
    return [_Char(ch, x + 5 * i, HEIGHT - top, 11.0, False, False) for i, ch in enumerate(text)]


def _grid(rows, top=100.0, step=20.0):
    cells = [[(COLUMNS[j], top + step * i, COLUMNS[j + 1], top + step * (i + 1)) for j in range(4)] for i in range(len(rows))]
    for left, right in ((0, 1), (2, 3)):  # each heading spans two columns
        cells[0][left] = (COLUMNS[left], top, COLUMNS[right + 1], top + step)
        cells[0][right] = None
    return (COLUMNS[0], top, COLUMNS[-1], top + step * len(rows)), cells


def _drawn(rows, top=100.0, shift=0.0):
    """PDFium's lines for a table: each row is one line with a gap between the cells."""
    return [[c for j, text in enumerate(row) for c in _chars(text, COLUMNS[j] + shift + 4, top + 20 * i + 14)] for i, row in enumerate(rows)]


def _read(lines, *grids):
    return _build_lines(_take_tables(lines, list(grids), HEIGHT), [])


def test_letters_inside_a_grid_become_a_markdown_table_in_place():
    lines = _read([_chars("मिलान कीजिए:", 50, 80), *_drawn(ROWS), _chars("कूट से चुनिए", 50, 190)], _grid(ROWS))
    assert [l.text for l in lines] == ["मिलान कीजिए:", *TABLE.split("\n"), "कूट से चुनिए"]
    assert [l.table for l in lines] == [False, True, True, True, True, False]


def test_text_wrapped_inside_a_cell_stays_in_its_cell():
    cells = [[(50, 100, 200, 120), (200, 100, 400, 120)], [(50, 120, 200, 160), (200, 120, 400, 160)]]
    lines = _read([_chars("क", 54, 114) + _chars("ख", 204, 114), _chars("सती प्रथा", 54, 134) + _chars("एक", 204, 134),
                   _chars("का निषेध", 54, 150)], ((50, 100, 400, 160), cells))
    assert lines[-1].text == "| सती प्रथा का निषेध | एक |"


@pytest.mark.parametrize("rows", [
    [("प्रश्न 6. किस", "", "", ""), ("A.", "चैत्य", "१.", "अमरावती")],  # a question's own box
    [("सूची १", "", "", ""), ("A", "", "", "")],  # one column of text: a frame, not a table
])
def test_boxes_that_are_not_tables_keep_their_lines(rows):
    lines = _read(_drawn(rows), _grid(rows))
    assert lines and not any(l.table for l in lines)


def test_no_letter_is_lost_when_the_grid_has_a_hole():
    box, cells = _grid(ROWS)
    cells[1][1] = None
    lines = _read(_drawn(ROWS), (box, cells))
    assert "चैत्य" in "".join(l.text for l in lines) and not any(l.table for l in lines)


def _table_lines(markdown=TABLE):
    lines = []
    for row in markdown.split("\n"):
        line = _line(row)
        line.table = True
        lines.append(line)
    return lines


def _with_table(number, rows=None):
    question = _question(number)
    return [question[0], *(rows or _table_lines()), *question[1:]]


def _plain_rows():
    return [_line("सूची १ सूची २"), _line("A. चैत्य १. अमरावती", bold="A."), _line("B. स्तूप २. कार्ले", bold="B.")]


def test_table_stays_in_the_question_and_options_are_untouched(pdf):
    pdf(_with_table(1))
    record = read_language_paper("x.pdf", "Hindi").records[0]
    assert record.stem == f"भारत की राजधानी 1 क्या है?\n\n{TABLE}"
    assert record.options["A"] == "विकल्प एक" and record.answer_label == "B"


MORE = [("C.", "स्तंभ", "३.", "बेसनगर"), ("D.", "मंदिर", "४.", "भीतरगांव")]
WHOLE = TABLE + "\n| C. | स्तंभ | ३. | बेसनगर |\n| D. | मंदिर | ४. | भीतरगांव |"


# The heading alone: its cells span two columns each, and no line below shows them
HEADING = ((50.0, 100.0, 450.0, 120.0), [[(50.0, 100.0, 250.0, 120.0), (250.0, 100.0, 450.0, 120.0)]])


def _body_grid(rows, top=40.0, step=20.0, shift=0.0):
    cells = [[(COLUMNS[j] + shift, top + step * i, COLUMNS[j + 1] + shift, top + step * (i + 1)) for j in range(4)]
             for i in range(len(rows))]
    return (COLUMNS[0] + shift, top, COLUMNS[-1] + shift, top + step * len(rows)), cells


def _stem(monkeypatch, *pages, between=()):
    """The stem of question 1 with its table drawn over several pages, (rows, grid) on each."""
    question = _question(1)
    read = [RichPage(n + 1, HEIGHT, _read(_drawn(rows, grid[0][1], grid[0][0] - COLUMNS[0]), grid))
            for n, (rows, grid) in enumerate(pages)]
    read[0].lines.insert(0, question[0])
    read[1].lines[:0] = between
    read[-1].lines += question[1:]
    monkeypatch.setattr(language_paper, "read_rich_pages", lambda path, tables=False: read)
    record = read_language_paper("x.pdf", "Hindi").records[0]
    assert record.options["A"] == "विकल्प एक" and record.answer_label == "B"
    return record.stem


@pytest.mark.parametrize("pieces", [
    [(ROWS, _grid(ROWS)), (MORE, _body_grid(MORE))],
    [(ROWS + MORE[:1], _grid(ROWS + MORE[:1])), (MORE[1:], _body_grid(MORE[1:]))],  # one row left over
    [(ROWS[:1], HEADING), (ROWS[1:] + MORE, _body_grid(ROWS[1:] + MORE))],  # only the heading fits
    [(ROWS, _grid(ROWS)), (MORE[:1], _body_grid(MORE[:1])), (MORE[1:], _body_grid(MORE[1:]))],
    [(ROWS, _grid(ROWS)), (ROWS[:1] + MORE, _grid(ROWS[:1] + MORE))],  # the heading is printed again
    [(ROWS, _grid(ROWS)), (MORE, _body_grid(MORE, shift=20.0))],  # facing pages with other margins
])
def test_table_over_a_page_break_is_one_table(monkeypatch, pieces):
    assert _stem(monkeypatch, *pieces).endswith(WHOLE)


def test_a_row_left_over_with_an_empty_cell_keeps_its_columns(monkeypatch):
    row = [("", "", "३.", "बेसनगर")]
    assert _stem(monkeypatch, (ROWS, _grid(ROWS)), (row, _body_grid(row))).endswith(TABLE + "\n|  |  | ३. | बेसनगर |")


def test_a_single_row_that_continues_no_table_stays_plain_text(monkeypatch):
    stem = _stem(monkeypatch, (ROWS, _grid(ROWS)), (MORE[:1], _body_grid(MORE[:1])), between=[_line("कूट से चुनिए")])
    assert TABLE in stem and stem.replace("\n", " ").endswith("कूट से चुनिए C.स्तंभ३.बेसनगर")


def test_only_single_rows_with_the_columns_of_the_table_beside_them_are_candidates():
    table, row, box = _grid(ROWS), _body_grid(MORE[:1]), ((50.0, 40.0, 450.0, 60.0), [[(50.0, 40, 53.0, 60), (53.0, 40, 450.0, 60)]])
    assert _without_lone_rows([row], [table], []) == [row] and _without_lone_rows([row], [], [table]) == [row]
    assert _without_lone_rows([row], [], []) == [] and _without_lone_rows([box], [table], [table]) == []
    assert _without_lone_rows([table, row], [table], []) == [table]


def test_the_date_and_address_chrome_prints_do_not_cut_a_table():
    pages = [RichPage(n, HEIGHT, [_line(f"मजकूर {word}"), _line("12/31/26, 1:28 AM"), _line(f"file:///paper.html {n}/4")])
             for n, word in enumerate(("एक", "दो", "तीन", "चार"), 1)]
    assert [[l.text for l in p.lines] for p in drop_running_lines(pages)] == [[f"मजकूर {w}"] for w in ("एक", "दो", "तीन", "चार")]


def test_table_in_an_explanation_stands_apart_from_the_text():
    assert format_lines([_line("पहला", bullet=True), *_table_lines(), _line("अंत")]) == f"- पहला\n\n{TABLE}\n\nअंत"


def test_review_is_told_when_a_table_was_lost(pdf):
    english = {1: EnglishQuestion(1, "Match 1:\n\n| A | B |\n|---|---|\n| a | 1 |\n| b | 2 |", {}, "B", "")}

    def messages(*question):
        pdf(*question)
        found = check_against_english(read_language_paper("x.pdf", "Hindi").records, english)
        return [i["message"] for i in found.get(1, []) if "table" in i["message"]]

    assert messages(_question(1)) == ["The question has a table in English; here it is plain lines."]
    assert messages(_with_table(1)) == []
    assert messages(_with_table(1, _table_lines(TABLE.rsplit("\n", 1)[0]))) == [
        "The table in the question has 1 rows under its header; the English has 2."]


# ---- Papers imported before tables were kept -------------------------------------------------------

@pytest.mark.anyio
async def test_repair_changes_layout_only_and_keeps_corrections(exam_id, pdf, capsys):  # noqa: F811
    pdf(_with_table(1, _plain_rows()), _with_table(2, _plain_rows()))
    await _import(exam_id)
    async with _session() as s:  # an admin corrected question 2 in review
        from sqlmodel import select
        from app.db.models.question import QuestionTranslation
        row = (await s.exec(select(QuestionTranslation).where(QuestionTranslation.language == L.HINDI)
                            .order_by(QuestionTranslation.question_id.desc()))).first()
        row.question_text = row.question_text.replace("स्तूप", "बड़ा स्तूप")
        s.add(row)
        await s.commit()
    before, english = await _texts(L.HINDI), await _texts(L.ENGLISH)
    pdf(_with_table(1), _with_table(2))

    assert await script.main(session_factory=_session) == 0
    assert "would repair [1]" in capsys.readouterr().out and await _texts(L.HINDI) == before

    assert await script.main(exam_id, apply=True, session_factory=_session) == 0
    assert "repaired [1], left alone (words differ from the PDF) [2]" in capsys.readouterr().out
    stems, options, solutions = await _texts(L.HINDI)
    assert stems == [f"भारत की राजधानी 1 क्या है?\n\n{TABLE}", before[0][1]]
    assert (options, solutions) == (before[1], before[2]) and await _texts(L.ENGLISH) == english

    again = await service.repair_tables(exam_id, "hi", apply=True, session_factory=_session)
    assert again == {"repaired": [], "different_words": [2]}


@pytest.mark.anyio
async def test_one_unreadable_pdf_does_not_stop_the_repair(exam_id, pdf, capsys):  # noqa: F811
    pdf(_question(1), _question(2))
    await _import(exam_id)
    pdf([_line("scan")])
    assert await script.main(apply=True, session_factory=_session) == 1
    assert "FAILED, nothing changed" in capsys.readouterr().out


@pytest.mark.anyio
async def test_repair_adds_a_lost_row_and_clears_its_warning(exam_id, pdf):  # noqa: F811
    from sqlmodel import select
    from app.db.models.question import QuestionTranslation

    async def rows_warned():
        async with _session() as s:
            report = next(l for l in await service.import_status(s, exam_id) if l["code"] == "hi")["report"]
        return [i["question"] for i in report["issues"] if "table" in i["message"]]

    async with _session() as s:
        for row in (await s.exec(select(QuestionTranslation).where(QuestionTranslation.language == L.ENGLISH))).all():
            row.question_text += "\n\n| a | b |\n|---|---|\n| 1 | 2 |\n| 3 | 4 |"
            s.add(row)
        await s.commit()
    short = _table_lines(TABLE.rsplit("\n", 1)[0]) + [_line("B. स्तूप २. कार्ले")]
    pdf(_with_table(1, short), _with_table(2, short))
    await _import(exam_id)
    assert await rows_warned() == [1, 2]
    pdf(_with_table(1), _with_table(2, short))
    result = await service.repair_tables(exam_id, "hi", apply=True, session_factory=_session)
    assert result == {"repaired": [1], "different_words": []}
    stems, _, _ = await _texts(L.HINDI)
    assert stems[0].endswith(TABLE) and await rows_warned() == [2]
