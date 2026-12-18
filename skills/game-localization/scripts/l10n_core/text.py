"""What is inside a string: placeholders, markup tags, scripts, plural categories."""
import json
import re
import unicodedata
from collections import Counter
from functools import lru_cache
from pathlib import Path

DATA = Path(__file__).resolve().parent / "data"

# ---------------------------------------------------------------- placeholders

BRACE = re.compile(r"\{([A-Za-z_][\w.]*|\d+)(,\s*-?\d+)?(:[^{}]*)?\}")
PRINTF = re.compile(r"%(?:(\d+)\$|\(([\w.]+)\))?[-+0#]*(?:\d+|\*)?(?:\.(?:\d+|\*))?(?:hh|h|ll|l|z)?([sdiufFeEgGxXoc@])")
DOLLAR = re.compile(r"\$\{([^{}]+)\}")
DOUBLE = re.compile(r"\{\{\s*-?\s*([\w.]+)\s*(,[^{}]*)?\}\}")
STYLES = ("brace", "printf", "double-brace", "dollar", "icu")


class Token:
    """One placeholder. `name` identifies the argument, `spec` is its formatting."""

    def __init__(self, name, spec, start, end, ordered=False):
        self.name, self.spec, self.start, self.end, self.ordered = name, spec, start, end, ordered


def _blank(text, start, end):
    return text[:start] + "\0" * (end - start) + text[end:]


def placeholders(text, styles):
    """Return (tokens, leftover text). Matched tokens and escapes become NUL in the leftover."""
    found = []

    def take(pattern, build):
        nonlocal text
        for match in list(pattern.finditer(text)):
            found.append(build(match))
            text = _blank(text, *match.span())

    if "printf" in styles:
        text = text.replace("%%", "\0\0")
        take(PRINTF, lambda m: Token("%" + (m[1] or m[2] or m[3]), m[3], *m.span(), ordered=not (m[1] or m[2])))
    if "double-brace" in styles:
        take(DOUBLE, lambda m: Token("{{%s}}" % m[1], m[2] or "", *m.span()))
    if "dollar" in styles:
        take(DOLLAR, lambda m: Token("${%s}" % m[1], "", *m.span()))
    if "brace" in styles:
        text = text.replace("{{", "\0\0")
        # "}}" is an escape only when it does not close a placeholder such as {0}.
        take(BRACE, lambda m: Token("{%s}" % m[1], (m[2] or "") + (m[3] or ""), *m.span()))
        text = text.replace("}}", "\0\0")
    found.sort(key=lambda t: t.start)
    return found, text


class IcuError(ValueError):
    pass


def parse_icu(text):
    """Parse an ICU message. Return a list of (name, type, {selector: [args]})."""
    args, end = _icu_message(text, 0, False, False)
    if end != len(text):
        raise IcuError("unexpected '}'")
    return args


def _icu_message(text, i, nested, plural):
    args = []
    while i < len(text):
        char = text[i]
        if char == "'":
            following = text[i + 1:i + 2]
            if following == "'":
                i += 2
            elif following in ("{", "}") or (plural and following == "#"):
                close = text.find("'", i + 1)
                i = len(text) if close < 0 else close + 1
            else:
                i += 1
        elif char == "{":
            arg, i = _icu_arg(text, i + 1)
            args.append(arg)
        elif char == "}":
            if nested:
                return args, i
            raise IcuError("unexpected '}'")
        else:
            i += 1
    if nested:
        raise IcuError("missing '}'")
    return args, i


def _icu_arg(text, i):
    match = re.compile(r"\s*([\w.]+)\s*([,}])").match(text, i)
    if not match:
        raise IcuError("bad argument near '%s'" % text[i:i + 12])
    name, i = match[1], match.end()
    if match[2] == "}":
        return (name, "", {}), i
    match = re.compile(r"\s*(\w+)\s*([,}])").match(text, i)
    if not match:
        raise IcuError("bad argument type for '%s'" % name)
    kind, i = match[1], match.end()
    if match[2] == "}":
        return (name, kind, {}), i
    if kind not in ("plural", "select", "selectordinal"):
        close = text.find("}", i)
        if close < 0:
            raise IcuError("missing '}'")
        return (name, kind, {}), close + 1
    branches = {}
    offset = re.compile(r"\s*offset:\d+").match(text, i)
    i = offset.end() if offset else i
    while True:
        match = re.compile(r"\s*(}|(=\d+|[\w-]+)\s*\{)").match(text, i)
        if not match:
            raise IcuError("bad branch in '%s'" % name)
        i = match.end()
        if match[1] == "}":
            return (name, kind, branches), i
        inner, i = _icu_message(text, i, True, kind != "select")
        branches[match[2]] = inner
        i += 1


def icu_names(args):
    """Every argument name used anywhere in a parsed message."""
    names = set()
    for name, _, branches in args:
        names.add(name)
        for inner in branches.values():
            names |= icu_names(inner)
    return names


def icu_choices(args):
    """Yield every (name, type, selectors), nested ones included."""
    for name, kind, branches in args:
        if branches:
            yield name, kind, list(branches)
        for inner in branches.values():
            yield from icu_choices(inner)


def icu_longest(text):
    """Flatten an ICU message to its longest plain branch, for width estimates."""
    out, i = [], 0
    while i < len(text):
        if text[i] != "{":
            if text[i] != "'":
                out.append(text[i])
            i += 1
            continue
        try:
            (name, kind, branches), end = _icu_arg(text, i + 1)
        except IcuError:
            return text
        if branches:
            bodies = []
            j = text.index(",", text.index(",", i) + 1) + 1
            while True:
                match = re.compile(r"\s*(?:offset:\d+\s*)?(}|(=\d+|[\w-]+)\s*\{)").match(text, j)
                if not match or match[1] == "}":
                    break
                _, close = _icu_message(text, match.end(), True, kind != "select")
                bodies.append(icu_longest(text[match.end():close]).replace("#", "{%s}" % name))
                j = close + 1
            out.append(max(bodies, key=len))
        else:
            out.append("{%s}" % name)
        i = end
    return "".join(out)


# ------------------------------------------------------------------------ tags

ANGLE = re.compile(r"<(/?)([A-Za-z][\w-]*)((?:\s|=)[^<>]*?|)(/?)>|<(#)[0-9A-Fa-f]{3,8}>")
BBCODE = re.compile(
    r"\[(/?)(b|i|u|s|code|center|left|right|fill|indent|url|hint|img|font|font_size|color|bgcolor|fgcolor|"
    r"outline_size|outline_color|table|cell|ul|ol|lang|p|dropcap|opentype_features|wave|tornado|shake|fade|"
    r"rainbow|pulse|lb|rb|br)((?:\s|=)[^\[\]]*)?\]")
VOID = {"br", "sprite", "quad", "img", "hr", "space", "pos", "voffset", "indent", "lb", "rb", "page", "cr", "nbsp"}


def tags(text, styles):
    """Return a list of (raw, name, opens, closes) in order."""
    found = []
    if "angle" in styles:
        for m in ANGLE.finditer(text):
            name = (m[2] or "color").lower()
            found.append((m.start(), m[0], name, not m[1], bool(m[1] or m[4])))
    if "bbcode" in styles:
        for m in BBCODE.finditer(text):
            found.append((m.start(), m[0], m[2], not m[1], bool(m[1])))
    return [entry[1:] for entry in sorted(found)]


def strip_tags(text, styles):
    """Remove markup; an inline picture counts as one full-width blank."""
    def sub(match):
        name = (match[2] or "").lower()
        return "　" if name in ("sprite", "quad", "img") and not match[1] else "\n" if name == "br" else ""
    if "angle" in styles:
        text = ANGLE.sub(sub, text)
    if "bbcode" in styles:
        text = BBCODE.sub(sub, text)
    return text


def nesting_error(text, styles):
    """Describe the first badly nested tag, or return None."""
    stack = []
    for raw, name, opens, closes in tags(text, styles):
        if name in VOID or (opens and closes):
            continue
        if opens:
            stack.append(name)
        elif not stack:
            return "%s closes nothing" % raw
        elif stack.pop() != name:
            return "%s closes the wrong tag" % raw
    return "<%s> is never closed" % stack[-1] if stack else None


def bag_diff(source, target):
    """Compare two lists as multisets. Return (missing, added)."""
    a, b = Counter(source), Counter(target)
    return sorted((a - b).elements()), sorted((b - a).elements())


# --------------------------------------------------------------------- scripts

RANGES = [
    ("Hangul", 0x1100, 0x11FF), ("Hangul", 0x3130, 0x318F), ("Hangul", 0xAC00, 0xD7A3),
    ("Kana", 0x3041, 0x30FA), ("Kana", 0x30FD, 0x30FF), ("Kana", 0xFF66, 0xFF9D),
    ("Han", 0x3400, 0x4DBF), ("Han", 0x4E00, 0x9FFF), ("Han", 0xF900, 0xFAFF), ("Han", 0x20000, 0x323AF),
    ("Latin", 0x41, 0x5A), ("Latin", 0x61, 0x7A), ("Latin", 0xC0, 0x24F), ("Latin", 0x1E00, 0x1EFF),
    ("Greek", 0x370, 0x3FF), ("Cyrillic", 0x400, 0x52F), ("Hebrew", 0x590, 0x5FF),
    ("Arabic", 0x600, 0x6FF), ("Arabic", 0x750, 0x77F), ("Devanagari", 0x900, 0x97F), ("Thai", 0xE00, 0xE7F),
]
LOCALE_SCRIPTS = {
    "ko": {"Hangul"}, "ja": {"Kana", "Han"}, "zh": {"Han"}, "el": {"Greek"}, "th": {"Thai"},
    "ru": {"Cyrillic"}, "uk": {"Cyrillic"}, "be": {"Cyrillic"}, "bg": {"Cyrillic"}, "mk": {"Cyrillic"},
    "mn": {"Cyrillic"}, "kk": {"Cyrillic"}, "ky": {"Cyrillic"}, "ar": {"Arabic"}, "fa": {"Arabic"},
    "ur": {"Arabic"}, "he": {"Hebrew"}, "hi": {"Devanagari"}, "mr": {"Devanagari"}, "ne": {"Devanagari"},
    "sr": {"Cyrillic", "Latin"},
}
RTL = {"ar", "fa", "he", "ur", "yi", "ps", "ckb", "ug"}


def language(locale):
    return re.split(r"[-_]", locale)[0].lower()


def locale_chain(locale):
    """Names a rule may be filed under, most specific last: zh, zh-Hant, zh-TW."""
    chain, low = [language(locale)], locale.replace("_", "-").lower()
    if chain[0] == "zh":
        traditional = any(part in low.split("-") for part in ("hant", "tw", "hk", "mo"))
        chain.append("zh-Hant" if traditional else "zh-Hans")
    if locale not in chain:
        chain.append(locale)
    return chain


def scripts_of(locale):
    return LOCALE_SCRIPTS.get(language(locale), {"Latin"})


@lru_cache(maxsize=None)
def script(char):
    code = ord(char)
    for name, low, high in RANGES:
        if low <= code <= high:
            return name
    return None


def has_letters(text):
    return any(unicodedata.category(c)[0] == "L" for c in text)


# --------------------------------------------------------------------- plurals

@lru_cache(maxsize=None)
def _plural_table():
    table = {}
    for group in json.loads((DATA / "plurals.json").read_text(encoding="utf-8"))["groups"]:
        for locale in group["locales"]:
            table[locale] = (group["required"], group["optional"])
    return table


def plural_categories(locale):
    """Return ({required category: example numbers}, [optional categories]) or None if unknown."""
    return _plural_table().get(language(locale))


def plural_examples(locale, category):
    """Numbers that use this form. `category` is a name or a gettext index."""
    required = (plural_categories(locale) or ({}, []))[0]
    if category.isdigit():
        return dict(enumerate(required.values())).get(int(category), [])
    return required.get(category, [])
