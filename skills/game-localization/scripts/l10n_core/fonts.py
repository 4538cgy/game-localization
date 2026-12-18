"""Read which characters a font has, and how wide they are, straight from the file."""
import re
import struct
from pathlib import Path

from . import L10nError


def read_sfnt(data, label):
    """Return ({codepoint: glyph id}, {glyph id: advance in em}) for a TTF, OTF or the first face of a TTC."""
    if data[:4] in (b"wOFF", b"wOF2"):
        raise L10nError(f"{label}: compressed web font; point to the TTF or OTF, or use a character list")
    base = struct.unpack(">I", data[12:16])[0] if data[:4] == b"ttcf" else 0
    if data[base:base + 4] not in (b"\0\1\0\0", b"OTTO", b"true"):
        raise L10nError(f"{label}: not a TTF, OTF or TTC font")
    count = struct.unpack(">H", data[base + 4:base + 6])[0]
    tables = {}
    for i in range(count):
        tag, _, offset, length = struct.unpack(">4sIII", data[base + 12 + i * 16:base + 28 + i * 16])
        tables[tag.decode("latin-1")] = (offset, length)
    if "cmap" not in tables:
        raise L10nError(f"{label}: font has no character map")
    return _cmap(data, tables["cmap"][0]), _advances(data, tables)


def _cmap(data, start):
    chars = {}
    for i in range(struct.unpack(">H", data[start + 2:start + 4])[0]):
        platform, encoding, offset = struct.unpack(">HHI", data[start + 4 + i * 8:start + 12 + i * 8])
        if not (platform == 0 and encoding != 5 or platform == 3 and encoding in (1, 10)):
            continue
        at = start + offset
        kind = struct.unpack(">H", data[at:at + 2])[0]
        if kind == 4:
            half = struct.unpack(">H", data[at + 6:at + 8])[0]
            n, p = half // 2, at + 14
            ends = struct.unpack(f">{n}H", data[p:p + half])
            starts = struct.unpack(f">{n}H", data[p + half + 2:p + 2 * half + 2])
            deltas = struct.unpack(f">{n}H", data[p + 2 * half + 2:p + 3 * half + 2])
            ranges_at = p + 3 * half + 2
            ranges = struct.unpack(f">{n}H", data[ranges_at:ranges_at + half])
            for s in range(n):
                for code in range(starts[s], min(ends[s], 0xFFFE) + 1):
                    glyph = code
                    if ranges[s]:
                        where = ranges_at + s * 2 + ranges[s] + (code - starts[s]) * 2
                        if where + 2 > len(data):
                            continue
                        glyph = struct.unpack(">H", data[where:where + 2])[0]
                        if not glyph:
                            continue
                    glyph = (glyph + deltas[s]) & 0xFFFF
                    if glyph:
                        chars.setdefault(code, glyph)
        elif kind == 6:
            first, n = struct.unpack(">HH", data[at + 6:at + 10])
            for k, glyph in enumerate(struct.unpack(f">{n}H", data[at + 10:at + 10 + n * 2])):
                if glyph:
                    chars.setdefault(first + k, glyph)
        elif kind == 12:
            for g in range(struct.unpack(">I", data[at + 12:at + 16])[0]):
                low, high, glyph = struct.unpack(">III", data[at + 16 + g * 12:at + 28 + g * 12])
                for code in range(low, min(high, 0x10FFFF) + 1):
                    if glyph + code - low:
                        chars.setdefault(code, glyph + code - low)
    return chars


def _advances(data, tables):
    if not {"head", "hhea", "hmtx"} <= set(tables):
        return {}
    units = struct.unpack(">H", data[tables["head"][0] + 18:tables["head"][0] + 20])[0]
    count = struct.unpack(">H", data[tables["hhea"][0] + 34:tables["hhea"][0] + 36])[0]
    if not units or not count:
        return {}
    at = tables["hmtx"][0]
    widths = {i: struct.unpack(">H", data[at + i * 4:at + i * 4 + 2])[0] / units for i in range(count)}
    widths[None] = widths[count - 1]  # later glyphs repeat the last width
    return widths


class FontSet:
    """A font and its fallbacks for one locale, or a plain list of characters."""

    def __init__(self, root, spec):
        self.faces, self.chars = [], set(spec.get("ignore", ""))
        for rel in spec.get("files", []):
            path = Path(root) / rel
            if not path.is_file():
                raise L10nError(f"font not found: {path}")
            self.faces.append(read_sfnt(path.read_bytes(), rel))
        for rel in spec.get("chars", []):
            path = Path(root) / rel
            if not path.is_file():
                raise L10nError(f"character list not found: {path}")
            text = path.read_text(encoding="utf-8-sig")
            if path.suffix == ".fnt":  # AngelCode BMFont, text variant
                self.chars |= {chr(int(n)) for n in re.findall(r"^char\s+id=(\d+)", text, re.M)}
            else:
                self.chars |= set(text)

    def missing(self, text):
        """Characters no face can draw. Blanks, joiners and variation selectors are not glyphs."""
        out = []
        for char in text:
            code = ord(char)
            invisible = char.isspace() or code < 32 or 0x200B <= code <= 0x200F or 0x202A <= code <= 0x202E \
                or 0x2060 <= code <= 0x2069 or 0xFE00 <= code <= 0xFE0F
            if invisible or char in self.chars or char in out:
                continue
            if not any(code in face[0] for face in self.faces):
                out.append(char)
        return out

    def advance(self, char):
        for chars, widths in self.faces:
            glyph = chars.get(ord(char))
            if glyph is not None and widths:
                return widths.get(glyph, widths[None])
        return None
