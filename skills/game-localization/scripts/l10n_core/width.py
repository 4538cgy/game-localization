"""Estimate how wide a string is and how many lines it needs.

Widths are in em: 1.0 is the font size. Without a font file the numbers are rough averages
of common sans-serif fonts. They find strings worth looking at; only the real screen decides.
"""
import unicodedata

NARROW = set("iljI.,:;'|!`´ì í î ï·")
WIDE = set("mwMW@%—…")
# No line may start with these, and none may end with those (a small common subset).
NO_START = set("、。，．・：；！？）」』】〕〉》］｝ー々ぁぃぅぇぉっゃゅょゎァィゥェォッャュョヮ…‥,.!?:;)]}%")
NO_END = set("（「『【〔〈《［｛([{")


def char_width(char, fonts=None):
    if fonts is not None:
        real = fonts.advance(char)
        if real is not None:
            return real
    category = unicodedata.category(char)
    if category in ("Mn", "Me", "Cf", "Cc"):
        return 0.0
    if unicodedata.east_asian_width(char) in ("W", "F"):
        return 1.0
    if char == " ":
        return 0.28
    if char in NARROW:
        return 0.3
    if char in WIDE:
        return 0.88
    if char.isdigit():
        return 0.56
    if category == "Lu":
        return 0.68
    return 0.54


def line_width(text, fonts=None):
    return sum(char_width(c, fonts) for c in text)


def _breaks_freely(char):
    """Chinese and Japanese break between characters. Hangul is treated as words, like most game UIs want."""
    if 0xAC00 <= ord(char) <= 0xD7A3:
        return False
    return unicodedata.east_asian_width(char) in ("W", "F")


def _pieces(line):
    """Split into parts that must stay together."""
    pieces, current = [], ""
    for char in line:
        if char == " ":
            pieces.append(current + char)
            current = ""
        elif _breaks_freely(char):
            previous = (current or (pieces[-1] if pieces else ""))[-1:]
            if char in NO_START or previous in NO_END:
                current += char
            else:
                if current:
                    pieces.append(current)
                current = char
        else:
            if current and _breaks_freely(current[-1]) and char not in NO_START and current[-1] not in NO_END:
                pieces.append(current)
                current = ""
            current += char
    if current:
        pieces.append(current)
    return pieces


def wrap(text, limit, fonts=None):
    """Greedy wrap. Return the width of each line; a word wider than the limit stays whole."""
    widths = []
    for line in text.split("\n"):
        used = trailing = 0.0
        for piece in _pieces(line):
            solid = line_width(piece.rstrip(" "), fonts)
            full = line_width(piece, fonts)
            if used + trailing and used + trailing + solid > limit + 1e-9:
                widths.append(used)
                used = trailing = 0.0
            used += trailing + solid
            trailing = full - solid
        widths.append(used)
    return widths
