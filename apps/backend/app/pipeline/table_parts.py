"""Drawn tables that a page break cuts in two: which pieces belong together, by their column lines.

A single row left over for the next page is not a table by itself, and looks like any bordered box. It is
taken as part of a table only when its column lines continue the table on the page before or after it.
"""
import re
from typing import Any, List, Optional, Sequence, Tuple

# Points two pieces of the same table may be apart; measured from the table's own left border, because
# facing pages can have different margins
_TOLERANCE = 3.0


def column_edges(box: Sequence[float], cell_rows: List[List[Any]]) -> List[float]:
    """Where each column starts, then where the table ends, from its left border. Cells are boxes or None."""
    columns = zip(*cell_rows)
    lefts = [min((cell[0] for cell in column if cell), default=box[0]) for column in columns]
    return [left - box[0] for left in lefts] + [box[2] - box[0]]


def map_columns(edges: List[float], wider: List[float]) -> Optional[List[int]]:
    """For each column of `edges`, the column of `wider` that starts at the same line; None if they differ.

    The piece with a merged heading ("List I" over two columns) has fewer columns than the other one.
    """
    if abs(edges[-1] - wider[-1]) > _TOLERANCE:
        return None
    places = []
    for edge in edges[:-1]:
        near = min(range(len(wider) - 1), key=lambda j: abs(wider[j] - edge))
        if abs(wider[near] - edge) > _TOLERANCE:
            return None
        places.append(near)
    return places if len(set(places)) == len(places) else None


def clean_row(row: List[Optional[str]]) -> Tuple[str, ...]:
    return tuple(re.sub(r"\s+", " ", cell or "").strip() for cell in row)


def without_repeated_header(first: List[List[Any]], rest: List[List[Any]]) -> List[List[Any]]:
    """The rows of the second piece without the heading, which some PDFs print again on every page."""
    return rest[1:] if first and rest and clean_row(first[0]) == clean_row(rest[0]) else rest


def text_columns(rows: List[List[Optional[str]]]) -> List[int]:
    """The columns that hold any text."""
    cleaned = [clean_row(row) for row in rows]
    return [j for j in range(max(map(len, cleaned), default=0)) if any(j < len(r) and r[j] for r in cleaned)]


def is_table(rows: List[List[Optional[str]]]) -> bool:
    """Whether there is more than a frame around one line or one column of text."""
    return sum(1 for row in rows if any(clean_row(row))) >= 2 and len(text_columns(rows)) >= 2
