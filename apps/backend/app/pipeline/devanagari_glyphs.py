"""Rebuilds Devanagari text from the shapes a PDF draws, for PDFs whose own text table is wrong.

WeasyPrint names a shape after the whole syllable it was first seen in: once "सि" has been drawn, every
"स" reads back as "सि", and the short-i sign reads back as nothing at all. What stays right is the
embedded font: its character map says which shape is which plain letter. The remaining shapes (half
letters, conjuncts) are worked out from the wrong table by taking away the letters that belong to
neighbouring shapes. Short-i signs have no usable name at all; their outline shows whether a dot (सिं)
or a reph (र्षि) is drawn on them.

Shapes come in the order they are drawn, so the short-i sign is moved behind its consonant and the reph
(र् drawn on top) in front of it. A shape that cannot be identified becomes U+FFFD, never a guess, so the
quality check reports the question.
"""
import io
import re
import unicodedata
from collections import Counter, defaultdict
from typing import Dict, List, Optional, Set, Tuple

from app.config.logger import setup_logger
from app.pipeline.truetype_outlines import Contour, TrueTypeOutlines

logger = setup_logger("DevanagariGlyphs")

UNKNOWN = "\ufffd"
SHORT_I, VIRAMA, NUKTA, RA = "\u093f", "\u094d", "\u093c", "\u0930"
REPH = RA + VIRAMA
# Shape numbers travel through PDFium as private-use characters
_PUA_START, _PUA_SIZE = 0xE000, 0x1900

_CONSONANT = re.compile(r"[\u0915-\u0939\u0958-\u095f\u0978-\u097f]")
_BASE = re.compile(r"[\u0904-\u0939\u0958-\u0961\u0972-\u097f]")  # consonants and independent vowels
_SIGN = re.compile(r"[\u0900-\u0903\u093a-\u093c\u093e-\u094f\u0955-\u0957\u0962\u0963]")
_DEVANAGARI = re.compile(r"[\u0900-\u097f]")
# Letters whose dotted form (क़ ख़ ग़ ज़ ड़ ढ़ फ़ य़) has shapes of its own
_NUKTA_BASES = set("कखगजडढफय")
_SIGN_ORDER = {NUKTA: 0, "\u0901": 3, "\u0900": 3, "\u0902": 3, "\u0903": 4}


def _plain(text: str) -> str:
    return unicodedata.normalize("NFC", text)


def _parse_to_unicode(cmap: str) -> Dict[int, str]:
    def text(value: str) -> str:
        return bytes.fromhex(value).decode("utf-16-be", "replace") if value else ""

    out: Dict[int, str] = {}
    for block in re.findall(r"beginbfchar(.*?)endbfchar", cmap, re.DOTALL):
        for code, value in re.findall(r"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]*)>", block):
            out[int(code, 16)] = text(value)
    for block in re.findall(r"beginbfrange(.*?)endbfrange", cmap, re.DOTALL):
        for lo, hi, value in re.findall(r"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]*)>", block):
            first = text(value)
            for offset in range(int(hi, 16) - int(lo, 16) + 1):
                out[int(lo, 16) + offset] = first[:-1] + chr(ord(first[-1]) + offset) if first else ""
    return out


def _glyph_widths(font: dict) -> Dict[int, float]:
    widths: Dict[int, float] = {}
    items = [i.get_object() if hasattr(i, "get_object") else i for i in font.get("/W", [])]
    i = 0
    while i < len(items):
        if i + 1 < len(items) and isinstance(items[i + 1], list):
            for offset, w in enumerate(items[i + 1]):
                widths[int(items[i]) + offset] = float(w)
            i += 2
        elif i + 2 < len(items):
            for gid in range(int(items[i]), int(items[i + 1]) + 1):
                widths[gid] = float(items[i + 2])
            i += 3
        else:
            break
    return widths


class _Font:
    def __init__(self, name: str, letters: Dict[int, str], table: Dict[int, str], widths: Dict[int, float],
                 outlines: TrueTypeOutlines):
        self.name, self.letters, self.table, self.widths = name, letters, table, widths
        self.outlines = outlines


class GlyphTextDecoder:
    """Turns the private-use characters of a prepared PDF back into Devanagari text."""

    def __init__(self, pdf_bytes: bytes, meanings: Dict[int, str], unknown: Set[int]):
        self.pdf_bytes = pdf_bytes
        self.meanings = meanings
        self.unknown = unknown

    @classmethod
    def for_pdf(cls, data: bytes) -> Optional["GlyphTextDecoder"]:
        """A decoder when the PDF needs one: Devanagari fonts with a character map and no ActualText."""
        import pypdf
        from pypdf.generic import DecodedStreamObject, NameObject

        try:
            writer = pypdf.PdfWriter(clone_from=io.BytesIO(data))
            fonts: Dict[int, Tuple[dict, _Font]] = {}
            for page in writer.pages:
                resources = page.get("/Resources")
                for ref in ((resources.get_object() if resources else {}).get("/Font") or {}).values():
                    font = ref.get_object()
                    if id(font) not in fonts:
                        info = cls._read_font(font)
                        if info:
                            fonts[id(font)] = (font, info)
            if not fonts:
                return None
            for page in writer.pages:
                contents = page.get_contents()
                if contents is not None and b"/ActualText" in contents.get_data():
                    return None

            infos = [info for _, info in fonts.values()]
            # Regular and bold of one family number their shapes alike; when they don't, nothing can be shared
            letters: Dict[int, str] = {}
            for info in infos:
                for gid, ch in info.letters.items():
                    if letters.setdefault(gid, ch) != ch:
                        logger.warning("Devanagari fonts number their shapes differently; keeping the PDF's own text.")
                        return None
            for font, info in fonts.values():
                stream = DecodedStreamObject()
                stream.set_data(cls._shape_number_cmap(info, letters).encode("ascii"))
                font[NameObject("/ToUnicode")] = writer._add_object(stream)
            out = io.BytesIO()
            writer.write(out)
        except Exception as err:
            logger.warning(f"Could not prepare the PDF for reading by shapes: {err}")
            return None

        pdf_bytes = out.getvalue()
        meanings, unknown = _work_out_meanings(infos, letters, _shape_sequences(pdf_bytes))
        if unknown:
            logger.warning(f"{len(unknown)} Devanagari shape(s) could not be identified: {sorted(unknown)}")
        return cls(pdf_bytes, meanings, unknown)

    @staticmethod
    def _read_font(font: dict) -> Optional[_Font]:
        from pdfminer.pdffont import TrueTypeFont

        if font.get("/Subtype") != "/Type0" or "/ToUnicode" not in font or font.get("/Encoding") != "/Identity-H":
            return None
        child = font["/DescendantFonts"][0].get_object()
        descriptor = child["/FontDescriptor"].get_object()
        if "/FontFile2" not in descriptor:
            return None
        table = _parse_to_unicode(font["/ToUnicode"].get_object().get_data().decode("latin-1"))
        if not any(_DEVANAGARI.search(t) for t in table.values()):
            return None
        try:
            program = descriptor["/FontFile2"].get_object().get_data()
            cmap = TrueTypeFont(str(font.get("/BaseFont")), io.BytesIO(program)).create_unicode_map()
            outlines = TrueTypeOutlines(program)
        except Exception:
            return None
        letters = {gid: _plain(ch) for gid, ch in cmap.cid2unichr.items() if len(ch) == 1}
        if not any(_CONSONANT.match(ch) for ch in letters.values()):
            return None
        return _Font(str(font.get("/BaseFont")), letters, table, _glyph_widths(child), outlines)

    @staticmethod
    def _shape_number_cmap(info: _Font, letters: Dict[int, str]) -> str:
        """A text table that reads every Devanagari shape back as its number, other shapes as themselves."""
        entries = []
        for gid in sorted(set(info.table) | set(info.widths) | set(info.letters)):
            ch = letters.get(gid, "")
            if ch and not _DEVANAGARI.search(ch):
                entries.append(f"<{gid:04X}> <{ord(ch):04X}>")
            elif gid < _PUA_SIZE:
                entries.append(f"<{gid:04X}> <{_PUA_START + gid:04X}>")
        blocks = [entries[i:i + 100] for i in range(0, len(entries), 100)]
        body = "\n".join(f"{len(b)} beginbfchar\n" + "\n".join(b) + "\nendbfchar" for b in blocks)
        return (
            "/CIDInit /ProcSet findresource begin\n12 dict begin\nbegincmap\n"
            "/CMapName /Shapes def\n/CMapType 2 def\n"
            "1 begincodespacerange\n<0000> <FFFF>\nendcodespacerange\n"
            f"{body}\nendcmap\nCMapName currentdict /CMap defineresource pop\nend\nend"
        )

    def decode(self, chars: List[str]) -> List[Tuple[str, int]]:
        """[(text, index of the shape it came from)] for one line, in reading order."""
        out: List[Tuple[str, int]] = []
        syllable = _Syllable()
        for i, ch in enumerate(chars):
            code = ord(ch) if len(ch) == 1 else 0
            if not _PUA_START <= code < _PUA_START + _PUA_SIZE:
                out.extend(syllable.finish())
                out.append((ch, i))
                continue
            meaning = self.meanings.get(code - _PUA_START, UNKNOWN)
            if not meaning:  # an empty shape: its mark is part of the short-i sign drawn before
                continue
            if not (_BASE.match(meaning) or _SIGN.match(meaning)):  # digits, "।", an unknown shape
                out.extend(syllable.finish())
                out.extend((m, i) for m in meaning)
                continue
            if syllable.starts_new(meaning):
                out.extend(syllable.finish())
            syllable.add(meaning, i)
        out.extend(syllable.finish())
        return out


def _is_short_i(meaning: str) -> bool:
    return SHORT_I in meaning and not _CONSONANT.search(meaning.removeprefix(REPH))


class _Syllable:
    """One syllable collected in drawing order: [short i] half letters, base, signs, reph."""

    def __init__(self):
        self.reset()

    def reset(self):
        self.letters, self.signs = "", ""
        self.short_i = self.reph = False
        self.index = -1

    def starts_new(self, meaning: str) -> bool:
        if _is_short_i(meaning):
            return bool(self.letters) and not self.letters.endswith(VIRAMA) or bool(self.signs)
        if meaning.startswith(REPH) and not _CONSONANT.search(meaning[2:]):
            return False
        # A new base starts a new syllable unless a half letter (or a drawn halant) is waiting for it
        return bool(_BASE.match(meaning)) and bool(self.letters) and not self.letters.endswith(VIRAMA)

    def add(self, meaning: str, index: int) -> None:
        if self.index < 0:
            self.index = index
        if _is_short_i(meaning):  # possibly with a reph and an anusvara drawn on it
            self.short_i = True
            self.reph = self.reph or meaning.startswith(REPH)
            self.signs += meaning.removeprefix(REPH).replace(SHORT_I, "")
        elif meaning.startswith(REPH) and not _CONSONANT.search(meaning[2:]):
            self.reph = True
            self.signs += meaning[2:]
        elif _SIGN.match(meaning) and meaning[0] != VIRAMA and meaning[0] != NUKTA:
            self.signs += meaning
        else:
            self.letters += meaning

    def finish(self) -> List[Tuple[str, int]]:
        if self.index < 0:
            return []
        signs = (SHORT_I if self.short_i else "") + self.signs
        # Signs written as part of a conjunct shape ("हु") stay before the ones drawn on their own
        trailing = re.search(rf"(?:{_SIGN.pattern})+$", self.letters)
        letters = self.letters
        if trailing and signs and trailing.group(0)[-1] not in (VIRAMA, NUKTA):
            letters, signs = letters[: trailing.start()], trailing.group(0) + signs
        signs = "".join(sorted(signs, key=lambda s: _SIGN_ORDER.get(s, 1)))
        text = _plain((REPH if self.reph else "") + letters + signs)
        result = [(text, self.index)]
        self.reset()
        return result


def _shape_sequences(pdf_bytes: bytes) -> List[str]:
    import pypdfium2 as pdfium

    pdf = pdfium.PdfDocument(pdf_bytes)
    try:
        texts = []
        for page in pdf:
            textpage = page.get_textpage()
            texts.append(textpage.get_text_range())
            textpage.close()
        return texts
    finally:
        pdf.close()


def _hook_heights(contour: Contour) -> Set[int]:
    """Heights of the points at an outline's right end: a reph ends in a hook nothing else has."""
    right = max(x for x, _ in contour)
    return {y for x, y in contour if x > right - 70}


def _short_i_meaning(gid: int, fonts: List[_Font], reph_gids: List[int]) -> Optional[str]:
    """Short i with the marks drawn on it, read from its outline; None when the outline is unusual."""
    for font in fonts:
        contours = font.outlines.contours(gid)
        if not contours:
            continue
        body, marks = max(contours, key=len), len(contours) - 1
        hooks = [_hook_heights(max(c, key=len)) for g in reph_gids if (c := font.outlines.contours(g))]
        if hooks:
            reph = any(h <= _hook_heights(body) for h in hooks)
        else:  # no reph on its own in this font to compare with: a hooked sign has far more points
            plain = min((len(max(c, key=len)) for g, name in font.table.items()
                         if not name and (c := font.outlines.contours(g))), default=len(body))
            reph = len(body) > 1.3 * plain
        if marks > 2:
            return None
        return (REPH if reph else "") + SHORT_I + ("", "\u0902", "\u0901")[marks]
    return None


def _work_out_meanings(fonts: List[_Font], letters: Dict[int, str], texts: List[str]) -> Tuple[Dict[int, str], Set[int]]:
    """What every shape used in the document stands for, and the shapes that could not be worked out."""
    used: Counter = Counter()
    before: Dict[int, Counter] = defaultdict(Counter)
    for text in texts:
        previous = None
        for ch in text:
            gid = ord(ch) - _PUA_START
            if 0 <= gid < _PUA_SIZE:
                used[gid] += 1
                if previous is not None:
                    before[gid][previous] += 1
                previous = gid
            else:
                previous = None

    width: Dict[int, float] = {}
    for info in fonts[:1]:
        width.update(info.widths)
    for info in fonts[1:]:
        for gid, w in info.widths.items():
            width.setdefault(gid, w)

    def same_width(gid: int, other_gids: Set[int]) -> bool:
        return any(gid in f.widths and any(f.widths.get(o) == f.widths[gid] for o in other_gids) for f in fonts)

    # Signs that take room of their own (ा ि ी ो) share one width; every short-i variant has it too
    spacing_signs = {g for g, ch in letters.items() if ch in "\u093e\u093f\u0940"}
    reph_gids = [g for g in width if width[g] == 0 and any(
        f.table.get(g, "").startswith(REPH) and _CONSONANT.fullmatch(f.table[g][2:]) for f in fonts)]
    meanings: Dict[int, str] = {g: ch for g, ch in letters.items()}
    pending: Set[int] = set()

    for gid in used:
        if gid in meanings:
            continue
        in_fonts = [f for f in fonts if gid in f.table]
        if in_fonts and not any(f.outlines.contours(gid) for f in in_fonts):
            meanings[gid] = ""
            continue
        candidates = {_plain(f.table[gid]) for f in fonts if f.table.get(gid)}
        candidates = {c for c in candidates if _DEVANAGARI.search(c)}
        takes_no_room = width.get(gid, 1) == 0
        is_sign = takes_no_room or same_width(gid, spacing_signs)
        if not candidates:
            short_i = _short_i_meaning(gid, fonts, reph_gids) if is_sign and not takes_no_room else None
            if short_i:
                meanings[gid] = short_i
            else:
                pending.add(gid)
            continue
        cleaned = set()
        for text in candidates:
            text = text.replace(SHORT_I, "")
            signs = re.search(rf"(?:{_SIGN.pattern})*$", text).group(0)
            if is_sign:
                # The consonant in the name was drawn by the shape before it. Whatever else the name
                # holds belongs to this shape: "ट्रु" after ट is "्रु", not just "ु"
                drawn_before = {meanings.get(prev) for prev in before[gid]}
                only = drawn_before.pop() if len(drawn_before) == 1 else None
                if only and _CONSONANT.match(only) and text.startswith(only + VIRAMA) and len(text) > len(only) + 1:
                    text = text[len(only):]
                else:
                    text = (REPH if text.startswith(REPH) else "") + signs.lstrip(VIRAMA)
            cleaned.add(text)
        text = min(cleaned, key=len)
        if text:
            meanings[gid] = text
        else:
            pending.add(gid)

    # A conjunct named together with the half letter always drawn before it ("न्द्र" for द्र)
    half = {g: m for g, m in meanings.items() if m.endswith(VIRAMA) and len(m) > 1}
    for gid, text in list(meanings.items()):
        if gid in letters or not before[gid]:
            continue
        for prev, count in before[gid].items():
            prefix = half.get(prev)
            if prefix and text.startswith(prefix) and len(text) > len(prefix) and count == sum(before[gid].values()):
                meanings[gid] = text[len(prefix):]

    # Half letters named after nothing: fonts number them in the order of the full letters, so one
    # between two known half letters with the same distance to their full letters has that distance too
    gid_of = {ch: g for g, ch in letters.items() if len(ch) == 1}
    known = {}
    for gid, text in meanings.items():
        if len(text) == 2 and text[1] == VIRAMA and _CONSONANT.match(text[0]) and text[0] in gid_of:
            known[gid] = gid - gid_of[text[0]]
    for gid in sorted(pending):
        lower = max((g for g in known if g < gid), default=None)
        upper = min((g for g in known if g > gid), default=None)
        guess = None
        if lower is not None and upper is not None and known[lower] == known[upper]:
            guess = letters.get(gid - known[lower])
        elif upper is not None and lower is None and upper - gid == 1:
            guess = letters.get(gid - known[upper])
        if guess and _CONSONANT.match(guess):
            meanings[gid] = guess + VIRAMA
            continue
        # A dotted half letter is exactly as wide as the same half letter without the dot
        twins = {m for g, m in meanings.items() if len(m) == 2 and m[1] == VIRAMA and m[0] in _NUKTA_BASES
                 and any(gid in f.widths and f.widths.get(g) == f.widths[gid] for f in fonts)}
        if len(twins) == 1:
            meanings[gid] = _plain(twins.pop()[0] + NUKTA + VIRAMA)

    return meanings, {g for g in used if g not in meanings}
