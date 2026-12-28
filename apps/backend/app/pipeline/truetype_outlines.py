"""The outlines a TrueType font draws for a glyph: just enough of the format to tell marks apart.

`contours` gives the points of every closed outline, e.g. a short-i sign with an anusvara dot has one
outline for the sign and a small one for the dot.
"""
import struct
from typing import Dict, List, Tuple

Contour = List[Tuple[int, int]]


class TrueTypeOutlines:
    def __init__(self, program: bytes):
        self._data = program
        count = struct.unpack(">H", program[4:6])[0]
        self._tables: Dict[bytes, Tuple[int, int]] = {}
        for i in range(count):
            tag, _, offset, length = struct.unpack(">4sLLL", program[12 + 16 * i:28 + 16 * i])
            self._tables[tag] = (offset, length)
        head = self._tables[b"head"][0]
        long_offsets = struct.unpack(">h", program[head + 50:head + 52])[0] == 1
        loca, length = self._tables[b"loca"]
        raw = program[loca:loca + length]
        self._offsets = (
            struct.unpack(f">{len(raw) // 4}L", raw[: len(raw) // 4 * 4]) if long_offsets
            else tuple(2 * v for v in struct.unpack(f">{len(raw) // 2}H", raw[: len(raw) // 2 * 2]))
        )

    def contours(self, gid: int) -> List[Contour]:
        return [c for c in self._contours(gid, 0) if len(c) > 2]

    def _contours(self, gid: int, depth: int) -> List[Contour]:
        if depth > 5 or gid + 1 >= len(self._offsets) or self._offsets[gid + 1] <= self._offsets[gid]:
            return []
        data, pos = self._data, self._tables[b"glyf"][0] + self._offsets[gid]
        count = struct.unpack(">h", data[pos:pos + 2])[0]
        pos += 10
        return self._simple(pos, count) if count >= 0 else self._composite(pos, depth)

    def _simple(self, pos: int, count: int) -> List[Contour]:
        data = self._data
        if not count:
            return []
        ends = struct.unpack(f">{count}H", data[pos:pos + 2 * count])
        pos += 2 * count
        pos += 2 + struct.unpack(">H", data[pos:pos + 2])[0]  # skip hinting instructions
        total = ends[-1] + 1
        flags: List[int] = []
        while len(flags) < total:
            flag = data[pos]
            pos += 1
            flags.append(flag)
            if flag & 8:
                flags.extend([flag] * data[pos])
                pos += 1

        def axis(pos: int, short: int, same: int) -> Tuple[List[int], int]:
            value, out = 0, []
            for flag in flags[:total]:
                if flag & short:
                    value += data[pos] if flag & same else -data[pos]
                    pos += 1
                elif not flag & same:
                    value += struct.unpack(">h", data[pos:pos + 2])[0]
                    pos += 2
                out.append(value)
            return out, pos

        xs, pos = axis(pos, 2, 16)
        ys, pos = axis(pos, 4, 32)
        contours, start = [], 0
        for end in ends:
            contours.append(list(zip(xs[start:end + 1], ys[start:end + 1])))
            start = end + 1
        return contours

    def _composite(self, pos: int, depth: int) -> List[Contour]:
        data, contours = self._data, []
        while True:
            flags, gid = struct.unpack(">HH", data[pos:pos + 4])
            pos += 4
            size = 4 if flags & 1 else 2
            dx, dy = struct.unpack(">hh" if flags & 1 else ">bb", data[pos:pos + size]) if flags & 2 else (0, 0)
            pos += size
            pos += 2 if flags & 8 else 4 if flags & 0x40 else 8 if flags & 0x80 else 0  # scaling is not needed here
            contours += [[(x + dx, y + dy) for x, y in c] for c in self._contours(gid, depth + 1)]
            if not flags & 0x20:
                return contours
