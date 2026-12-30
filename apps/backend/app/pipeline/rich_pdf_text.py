"""Reads a digital PDF line by line with PDFium, keeping bold and bullets, and Devanagari letters intact.

Two users:
- Hindi/Marathi papers (`language_paper.py`) take all their text from here. The ordinary extractor
  (pypdf) breaks Devanagari: letters come out as control characters or in the order they are drawn.
- English papers keep the ordinary extractor's text; only the bold and bullets are read here and put
  back on the parsed solution (`rich_format.py`).

How Devanagari is recovered depends on what made the PDF:
- Chrome/Skia writes the real text next to the drawn shapes ("ActualText"), which PDFium honours. Its
  text only has false spaces inside words, removed by measuring the gap that is really drawn.
- WeasyPrint writes a wrong shape-to-letter table (one shape stands for whatever word it was first
  seen in). Its embedded fonts still say which shape is which letter, so the text is rebuilt from the
  shapes (`devanagari_glyphs.py`).
"""
import ctypes
import io
import re
import statistics
import unicodedata
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence, Tuple

from app.config.logger import setup_logger
from app.pipeline import devanagari_glyphs
from app.pipeline.table_parts import clean_row, column_edges, is_table, map_columns, without_repeated_header

logger = setup_logger("RichPdfText")

BULLET = "•"
_BULLET_CHARS = set("•●▪◦■\x7f")
_DEVANAGARI = re.compile(r"[\u0900-\u097f]")
_BOLD_FONT = re.compile(r"bold|black|heavy", re.IGNORECASE)
# A space inside Devanagari text is real when this share of the font size is left empty before the next letter
_REAL_GAP = 0.10
_QUESTION_START = re.compile(r"^(?:Q\s*\.?|प्रश्न|प्र\.?)\s*[0-9०-९]{1,3}\s*[.:)\-–]")


@dataclass
class TableGrid:
    """A drawn table, or the piece of one that is on this page."""
    edges: List[float]  # see column_edges()
    rows: List[List[str]]
    loose: List["RichLine"] = field(default_factory=list)  # a single row's own lines, used when no table continues it


@dataclass
class RichLine:
    text: str
    bold: List[bool]
    xs: List[float]
    y: float  # baseline, PDF points from the page bottom
    size: float
    bullet: bool = False
    table: bool = False  # a whole row of a drawn table, already written as markdown ("| a | b |")
    grid: Optional[TableGrid] = None  # the table the row belongs to

    @property
    def x0(self) -> float:
        return self.xs[0] if self.xs else 0.0


@dataclass
class RichPage:
    number: int
    height: float
    lines: List[RichLine] = field(default_factory=list)


@dataclass
class _Char:
    text: str
    x: float
    y: float
    size: float
    bold: Optional[bool]  # None: the font does not say (shapes drawn as Type 3)
    generated: bool
    right: float = 0.0  # where the pen stands after the character


def has_devanagari(text: str, share: float = 0.2) -> bool:
    letters = [c for c in text or "" if c.isalpha()]
    return bool(letters) and len(_DEVANAGARI.findall("".join(letters))) / len(letters) >= share


def _page_chars(textpage) -> List[List[_Char]]:
    """The page's characters in PDFium's reading order, split into its lines."""
    import pypdfium2.raw as raw

    lines: List[List[_Char]] = [[]]
    x, y = ctypes.c_double(), ctypes.c_double()
    name, flags, box = ctypes.create_string_buffer(256), ctypes.c_int(), raw.FS_RECTF()
    for i in range(raw.FPDFText_CountChars(textpage)):
        code = raw.FPDFText_GetUnicode(textpage, i)
        ch = chr(code) if code else ""
        if ch in "\r\n" and ch:
            if lines[-1]:
                lines.append([])
            continue
        if not ch or (code < 32 and code != 2):
            continue
        if code == 2:  # PDFium's mark for a hyphen at a line end
            ch = "-"
        raw.FPDFText_GetCharOrigin(textpage, i, x, y)
        size = raw.FPDFText_GetFontSize(textpage, i)
        length = raw.FPDFText_GetFontInfo(textpage, i, name, 256, ctypes.byref(flags))
        font = name.value.decode("utf-8", "replace") if length else ""
        right = box.right if raw.FPDFText_GetLooseCharBox(textpage, i, box) else x.value
        char = _Char(ch, x.value, y.value, size, bool(_BOLD_FONT.search(font)) if font else None,
                     raw.FPDFText_IsGenerated(textpage, i) == 1, right)
        previous = next((c for c in reversed(lines[-1]) if not c.generated), None)
        if previous and not char.generated and abs(previous.y - char.y) > 0.6 * max(previous.size, size, 1):
            lines.append([])
        lines[-1].append(char)
    return [line for line in lines if any(not c.text.isspace() for c in line)]


def _drop_false_spaces(line: List[_Char], glyphs: List[Tuple[float, float, float, float]]) -> List[_Char]:
    """Removes spaces PDFium guessed where the drawn letters actually touch.

    `glyphs` are (left, right by advance width, bottom, top) of everything drawn on the page.
    """
    row = None
    out: List[_Char] = []
    for i, c in enumerate(line):
        if c.text == " " and c.generated and 0 < i < len(line) - 1:
            following = line[i + 1]
            if row is None:
                row = [g for g in glyphs if g[2] - 1 <= following.y <= g[3] + 1]
            before = [g[1] for g in row if g[0] < following.x - 0.3]
            if before and (following.x - max(before)) / max(following.size, 1) < _REAL_GAP:
                continue
        out.append(c)
    return out


def _drop_repeated_clusters(line: List[_Char]) -> List[_Char]:
    """Drops text Chrome wrote twice for one drawing ("एंडोएंडोस्कोपी" where the page shows "एंडोस्कोपी").

    The second copy starts almost where the letter before it was drawn, which real repetition
    ("वेगवेगळे") never does: there the copy starts a full letter further right. The copy can be
    shorter than the original ("द्र्य" + "द्र्").
    """
    out = list(line)
    i = 1
    while i < len(out):
        step = out[i].x - out[i - 1].x
        if not out[i - 1].text.isspace() and _DEVANAGARI.match(out[i].text) and 0.01 < step < 0.15 * max(out[i].size, 1):
            for n in range(min(12, len(out) - i), 1, -1):
                copy = [c.text for c in out[i:i + n]]
                if any([c.text for c in out[i - back:i - back + n]] == copy for back in range(n, min(i, 12) + 1)):
                    del out[i:i + n]
                    break
            else:
                i += 1
            continue
        i += 1
    return out


def _resolve_bold(line: List[_Char]) -> List[bool]:
    """Letters whose font does not say take the bold of the letters around them ("पर्याय (A) अयोग्य")."""
    flags = [None if c.text.isspace() else c.bold for c in line]
    out: List[bool] = []
    for i, flag in enumerate(flags):
        if flag is None:
            left = next((f for f in reversed(flags[:i]) if f is not None), None)
            right = next((f for f in flags[i + 1:] if f is not None), None)
            flag = bool(left if right is None else right if left is None else left and right)
        out.append(flag)
    return out


def _small_dots(page) -> List[Tuple[float, float]]:
    """(right edge, vertical centre) of bullets drawn as shapes instead of characters."""
    dots = []
    for obj in page.get_objects(max_depth=3):
        if obj.type != 2:  # path
            continue
        left, bottom, right, top = obj.get_bounds()
        if 1.5 <= right - left <= 7 and 1.5 <= top - bottom <= 7 and abs((right - left) - (top - bottom)) < 1:
            dots.append((right, (bottom + top) / 2))
    return dots


def _has_ruling(page) -> bool:
    """Whether anything as wide as a table border is drawn: finding tables is slow, most pages have none."""
    return any(o.type == 2 and (b := o.get_bounds())[2] - b[0] > 40 for o in page.get_objects(max_depth=3))


def _table_grids(plumber_page) -> List[Tuple[Tuple[float, ...], List[List[Any]]]]:
    """(box, rows of cell boxes) of each drawn grid, measured from the page top like pdfplumber does."""
    grids = []
    for table in plumber_page.find_tables():
        rows = [row.cells for row in table.rows]
        # A bordered box (callout, question header) is a 1-column "table"; only real grids count
        if rows and max(len(r) for r in rows) >= 2:
            grids.append((table.bbox, rows))
    return grids


def _without_lone_rows(grids, before, after) -> List[Any]:
    """Leaves out grids of one row, unless they line up with the table ending the page before or opening the next."""
    def fit(a, b) -> bool:
        first, second = column_edges(*a), column_edges(*b)
        return map_columns(first, second) is not None or map_columns(second, first) is not None

    return [g for i, g in enumerate(grids) if len(g[1]) >= 2
            or (i == 0 and before and fit(before[-1], g)) or (i == len(grids) - 1 and after and fit(g, after[0]))]


def table_lines(grid: TableGrid, x: float, y: float, size: float) -> List[RichLine]:
    from app.pipeline.docling_ocr_extractor import rows_to_markdown

    return [RichLine(row, [False] * len(row), [x] * len(row), y - i, size, table=True, grid=grid)
            for i, row in enumerate(rows_to_markdown(grid.rows).split("\n"))]


def join_tables(first: TableGrid, second: TableGrid) -> Optional[TableGrid]:
    """One table from its pieces on two pages; None when their column lines differ."""
    edges = max(first.edges, second.edges, key=len)
    rows: List[List[List[str]]] = []
    for piece in (first, second):
        places = map_columns(piece.edges, edges)
        if places is None:
            return None
        rows.append([[row[places.index(j)] if j in places else "" for j in range(len(edges) - 1)] for row in piece.rows])
    joined = TableGrid(edges, rows[0] + without_repeated_header(*rows))
    return joined if is_table(joined.rows) else None


def _take_tables(raw_lines: List[List[_Char]], grids, height: float, dots: Sequence[Tuple[float, float]] = ()) -> List[Any]:
    """`raw_lines` with the lines inside each grid replaced by the grid's rows, as table RichLines.

    A single row stays a candidate: whether it continues a table is settled when all pages are read.
    """
    def inside(c: _Char, box) -> bool:
        return box[0] - 1 <= c.x <= box[2] + 1 and box[1] <= height - c.y <= box[3]

    items: List[Any] = list(raw_lines)
    for box, rows in grids:
        texts = [[""] * len(row) for row in rows]
        outside: List[Any] = []
        first: Optional[int] = None
        letters: List[_Char] = []
        taken: List[List[_Char]] = []
        lost = beside = False
        for item in items:
            if isinstance(item, RichLine) or not any(inside(c, box) for c in item if not c.generated):
                outside.append(item)
                continue
            rest: List[_Char] = []
            touched = set()
            for c in item:
                if not inside(c, box):
                    rest.append(c)
                    continue
                spot = next(((i, j) for i, row in enumerate(rows) for j, cell in enumerate(row) if cell
                             and cell[1] <= height - c.y < cell[3] and cell[0] - 1 <= c.x < cell[2] - 1), None)
                if spot is None:
                    lost = lost or not c.text.isspace()
                    continue
                if spot not in touched:  # the cell's next line of text
                    touched.add(spot)
                    texts[spot[0]][spot[1]] += " "
                texts[spot[0]][spot[1]] += c.text
                letters.append(c)
            if first is None:
                first = len(outside)
            taken.append(item)
            if any(not c.text.isspace() for c in rest):
                beside = True
                outside.append(rest)
        # Never at the price of text: a letter without a cell, or a question starting inside, keeps the lines
        if first is None or lost or any(_QUESTION_START.match(t.strip()) for row in texts for t in row):
            continue
        grid = TableGrid(column_edges(box, rows), [list(clean_row(row)) for row in texts])
        if not is_table(grid.rows):
            if len(rows) > 1 or beside or not letters:
                continue
            grid.loose = _build_lines(taken, dots)
        size = statistics.median(c.size for c in letters) or 1.0
        items = outside[:first] + table_lines(grid, box[0], height - box[1], size) + outside[first:]
    return items


def _build_lines(raw_lines: List[Any], dots: Sequence[Tuple[float, float]]) -> List[RichLine]:
    lines: List[RichLine] = []
    lone_bullets: List[Tuple[float, float]] = []
    for chars in raw_lines:
        if isinstance(chars, RichLine):
            lines.append(chars)
            continue
        while chars and chars[0].text.isspace():
            chars = chars[1:]
        while chars and chars[-1].text.isspace():
            chars = chars[:-1]
        bullet = False
        while chars and chars[0].text in _BULLET_CHARS:
            bullet, first = True, chars[0]
            chars = chars[1:]
            while chars and chars[0].text.isspace():
                chars = chars[1:]
            if not chars:
                lone_bullets.append((first.x, first.y))
        if not chars:
            continue
        lines.append(RichLine(
            text="".join(" " if c.text.isspace() else c.text for c in chars),
            bold=_resolve_bold(chars), xs=[c.x for c in chars],
            y=chars[0].y, size=statistics.median(c.size for c in chars) or 1.0, bullet=bullet,
        ))
    # Bullets kept apart from their line: characters on the same baseline, or dots drawn beside it
    marks = [(x, y) for x, y in lone_bullets]
    for x, y in marks:
        same_row = [l for l in lines if not l.table and abs(l.y - y) < 0.35 * l.size and l.x0 > x]
        if same_row:
            min(same_row, key=lambda l: l.x0).bullet = True
    for x, centre in dots:
        beside = [l for l in lines if not l.table and 0 < l.x0 - x < 3 * l.size and -0.1 * l.size < centre - l.y < 0.8 * l.size]
        if beside:
            min(beside, key=lambda l: abs(centre - l.y - 0.3 * l.size)).bullet = True
    return lines


def _compose(line: List[_Char]) -> List[_Char]:
    """One spelling per letter: "ऩ" typed as one or two characters, or "ॲ" typed as अ + ॅ, must compare equal."""
    out: List[_Char] = []
    for c in line:
        text = unicodedata.normalize("NFC", c.text)
        if text in "\u200c\u200d" and (not out or out[-1].text != "\u094d"):
            continue  # an invisible joiner only means something after a halant ("र्\u200dय")
        if out:
            joined = unicodedata.normalize("NFC", out[-1].text + text)
            joined = "\u0972" if joined == "\u0905\u0945" else joined
            if len(joined) == 1:
                out[-1] = _Char(joined, out[-1].x, out[-1].y, out[-1].size, out[-1].bold, out[-1].generated)
                continue
        out.extend(_Char(ch, c.x, c.y, c.size, c.bold, c.generated) for ch in text)
    return out


def read_rich_pages(pdf_path: str, tables: bool = False) -> List[RichPage]:
    """Every text line of the PDF with its bold letters and bullets, in reading order.

    With `tables`, drawn grids become markdown table rows instead of loose lines, as the English
    extractor writes them (`extract_digital_layout`). A row alone on its page that lines up with a table on
    the page beside it is given as a table of one row; `TableGrid.loose` has its plain lines.
    """
    import pypdfium2 as pdfium

    with open(pdf_path, "rb") as fh:
        data = fh.read()
    decoder = devanagari_glyphs.GlyphTextDecoder.for_pdf(data)
    pdf = pdfium.PdfDocument(decoder.pdf_bytes if decoder else data)
    plumber = None
    pages: List[RichPage] = []
    waiting = None  # the page read last: its tables are settled once the next page's are known
    before: List[Any] = []

    def finish(after: List[Any]) -> None:
        nonlocal waiting, before
        if waiting is None:
            return
        number, height, lines, grids, dots = waiting
        kept = _without_lone_rows(grids, before, after)
        if kept:
            lines = _take_tables(lines, kept, height, dots)
        pages.append(RichPage(number, height, _build_lines(lines, dots)))
        waiting, before = None, grids

    try:
        for index in range(len(pdf)):
            page = pdf[index]
            textpage = page.get_textpage()
            raw_lines = _page_chars(textpage)
            grids = []
            if tables and _has_ruling(page):
                if plumber is None:
                    import pdfplumber
                    plumber = pdfplumber.open(io.BytesIO(data))
                grids = _table_grids(plumber.pages[index])
            if decoder:
                raw_lines = [_decode_line(line, decoder) for line in raw_lines]
            elif any(_DEVANAGARI.match(c.text) for line in raw_lines for c in line):
                if plumber is None:
                    import pdfplumber
                    plumber = pdfplumber.open(io.BytesIO(data))
                source = plumber.pages[index]
                # The pen's position before and after each letter; boxes of slanted letters start too far left
                glyphs = [(c["matrix"][4], c["matrix"][4] + c["adv"] * c["matrix"][0],
                           source.height - c["bottom"], source.height - c["top"])
                          for c in source.chars if c["text"] != " "]
                raw_lines = [_drop_repeated_clusters(_drop_false_spaces(line, glyphs)) for line in raw_lines]
            raw_lines = [_compose(l) for l in raw_lines]
            if plumber is not None:
                plumber.pages[index].close()
            finish(after=grids)
            waiting = (index + 1, page.get_height(), raw_lines, grids, _small_dots(page))
            textpage.close()
            page.close()
        finish(after=[])
    finally:
        pdf.close()
        if plumber is not None:
            plumber.close()
    return pages


def _decode_line(line: List[_Char], decoder: "devanagari_glyphs.GlyphTextDecoder") -> List[_Char]:
    """Shapes to letters, run by run; every letter keeps the place and bold of a shape of its syllable."""
    kept: List[_Char] = []
    pen = float("-inf")
    for i, c in enumerate(line):
        if c.text == " " and c.generated:
            following = line[i + 1] if i + 1 < len(line) else None
            if following and (following.x - pen) / max(following.size, 1) < _REAL_GAP:
                continue
        else:
            pen = max(pen, c.right)
        kept.append(c)
    out: List[_Char] = []
    for text, source in decoder.decode([c.text for c in kept]):
        c = kept[source]
        out.extend(_Char(ch, c.x, c.y, c.size, c.bold, c.generated) for ch in text)
    return out
