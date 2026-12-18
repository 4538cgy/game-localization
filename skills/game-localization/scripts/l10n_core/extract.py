"""Find translation keys and hard-coded text in source code and data files.

This is a small lexer, not a compiler: it knows comments, strings and brackets. It can be fooled by
regular-expression literals in JavaScript and by text inside preprocessor lines.
"""
import json
import re
from dataclasses import dataclass, field

from . import L10nError
from . import text as T

LEXERS = {
    "csharp": {"line": ["//"], "block": [["/*", "*/"]], "quotes": "\"", "chars": True, "triple": ['"""'], "interpolation": "$", "verbatim": "@"},
    "gdscript": {"line": ["#"], "block": [], "quotes": "\"'", "triple": ['"""', "'''"]},
    "javascript": {"line": ["//"], "block": [["/*", "*/"]], "quotes": "\"'", "template": "`"},
    "c-like": {"line": ["//"], "block": [["/*", "*/"]], "quotes": "\"", "chars": True},
    "lua": {"line": ["--"], "block": [["--[[", "]]"]], "quotes": "\"'"},
    "python": {"line": ["#"], "block": [], "quotes": "\"'", "triple": ['"""', "'''"], "interpolation": "f"},
}
ESCAPES = {"n": "\n", "t": "\t", "r": "\r", "0": "\0", "\n": ""}


@dataclass
class Literal:
    start: int
    end: int
    text: str
    dynamic: bool  # built at run time: interpolation


@dataclass
class Found:
    keys: dict = field(default_factory=dict)      # (table, key) -> list of "file:line"
    dynamic: list = field(default_factory=list)   # (where, code)
    hardcoded: list = field(default_factory=list)  # (where, text, dynamic)
    files: int = 0


def unescape(raw):
    def one(m):
        return chr(int(m[1][1:], 16)) if m[1][0] in "ux" and len(m[1]) > 2 else ESCAPES.get(m[1], m[1])
    return re.sub(r"\\(u[0-9a-fA-F]{4}|x[0-9a-fA-F]{2}|[\s\S])", one, raw)


def lex(src, lang):
    """Return (literals, mask). The mask is the code with comments and string contents blanked."""
    literals, mask, i, n = [], list(src), 0, len(src)
    quotes, triples = lang.get("quotes", "\""), lang.get("triple", [])
    template, interpolation, verbatim = lang.get("template"), lang.get("interpolation", ""), lang.get("verbatim", "")

    def blank(start, end):
        for k in range(start, min(end, n)):
            if src[k] != "\n":
                mask[k] = " "

    while i < n:
        block = next((b for b in lang.get("block", []) if src.startswith(b[0], i)), None)
        if block:
            end = src.find(block[1], i + len(block[0]))
            end = n if end < 0 else end + len(block[1])
            blank(i, end)
            i = end
            continue
        if any(src.startswith(mark, i) for mark in lang.get("line", [])):
            end = src.find("\n", i)
            end = n if end < 0 else end
            blank(i, end)
            i = end
            continue
        char = src[i]
        if lang.get("chars") and char == "'":
            match = re.compile(r"'(?:\\.[^'\n]{0,8}|[^'\\\n])'").match(src, i)
            if match:
                blank(i, match.end())
                i = match.end()
            else:
                i += 1
            continue
        if char not in quotes and char != template:
            i += 1
            continue
        start = i
        prefix = re.compile(r"[$@&^A-Za-z]*\Z").search(src, max(0, i - 3), i)[0]
        is_verbatim = bool(verbatim) and verbatim in prefix
        is_live = (bool(interpolation) and interpolation in prefix) or (template is not None and char == template)
        triple = next((t for t in triples if src.startswith(t, i)), None)
        dynamic = False
        if triple:
            end = src.find(triple, i + 3)
            end = n if end < 0 else end
            literals.append(Literal(start, end + 3, src[i + 3:end], False))
            blank(i + 3, end)
            i = end + 3
            continue
        j, out = i + 1, []
        while j < n:
            c = src[j]
            if is_verbatim and c == '"':
                if src.startswith('""', j):
                    out.append('"')
                    j += 2
                    continue
                break
            if c == "\\" and not is_verbatim:
                out.append(src[j:j + 2])
                j += 2
                continue
            if c == char or (c == "\n" and not is_verbatim and char != template):
                break
            opens = is_live and (src.startswith("${", j) if char == template else c == "{" and not src.startswith("{{", j))
            if is_live and char != template and src.startswith("{{", j):
                out.append("{{")
                j += 2
                continue
            if opens:
                dynamic, depth, hole = True, 0, j
                while j < n:
                    if src[j] == "{":
                        depth += 1
                    elif src[j] == "}":
                        depth -= 1
                        if not depth:
                            break
                    elif src[j] == "\n" and char != template:
                        break
                    elif src[j] in "\"'`" and src[j] != char or src[j] == char == '"' and depth:
                        close = src.find(src[j], j + 1)
                        j = close if 0 < close else j
                    j += 1
                out.append(src[hole:j + 1])
                j += 1
                continue
            out.append(c)
            j += 1
        raw = "".join(out)
        literals.append(Literal(start, j + 1, raw if is_verbatim else unescape(raw), dynamic))
        blank(start + 1, j)
        i = j + 1
    return literals, "".join(mask)


def _arguments(mask, opening):
    """Split a call into argument spans. `opening` is the index of '('."""
    spans, depth, start = [], 0, opening + 1
    for i in range(opening, len(mask)):
        char = mask[i]
        if char in "([{":
            depth += 1
        elif char in ")]}":
            depth -= 1
            if not depth:
                spans.append((start, i))
                return spans, i + 1
        elif char == "," and depth == 1:
            spans.append((start, i))
            start = i + 1
    return spans, len(mask)


def looks_like_text(text, rule, source_locale):
    """Guess whether a literal is something a player reads."""
    if rule.get("text_pattern"):
        hit = re.search(rule["text_pattern"], text)
    else:
        own = T.scripts_of(source_locale) - {"Latin"}
        if own:
            hit = any(T.script(c) in own for c in text)
        else:  # in a Latin-script game, one word alone looks just like an identifier
            hit = re.search(r"[^\W\d_]{2,}[,.!?…:;]?\s+(?:\{?[^\W_]|[(<&])|[^\W\d_]{2,}[!?…]$", text)
    return bool(hit) and not any(re.search(p, text) for p in rule.get("ignore_text", []))


def _calls(specs):
    """Accept "L\\.T" or {"name": "GetString", "arg": 1}."""
    return [(spec, 0) if isinstance(spec, str) else (spec["name"], spec.get("arg", 0)) for spec in specs]


def extract(project, known=()):
    """Run every extract rule of the config. Return a Found.

    `known` holds the (table, key) pairs already in the source table. A literal equal to one of them counts as
    a use of it, because code often keeps keys in a list and translates them later.
    """
    found, seen = Found(), set()
    first = next(iter(project.files))
    for rule in project["extract"]:
        table = rule.get("table", first)
        if table not in project.files:
            raise L10nError(f"extract rule names an unknown table '{table}'")
        lexer = rule.get("lexer")
        if isinstance(lexer, str) and lexer not in LEXERS:
            raise L10nError(f"unknown lexer '{lexer}'; use {', '.join(LEXERS)} or an object")
        lexer = LEXERS.get(lexer) if isinstance(lexer, str) else lexer
        for path in _files(project.root, rule):
            src = path.read_text(encoding="utf-8-sig", errors="replace")
            rel = path.relative_to(project.root).as_posix()
            seen.add(rel)
            _scan(project, rule, lexer, table, rel, src, found, known)
    found.files = len(seen)
    return found


def _files(root, rule):
    skip = [p.replace("**/", "") if p.startswith("**/") else p for p in rule.get("exclude", [])]
    for path in sorted({p for pattern in rule.get("include", []) for p in root.glob(pattern)}):
        rel = path.relative_to(root)
        if path.is_file() and not any(rel.match(p) or _under(rel, p) for p in skip):
            yield path


def _under(rel, pattern):
    """'Editor/**' and 'Editor' both mean: any folder with that name."""
    name = pattern.removesuffix("/**").strip("/")
    return "*" not in name and f"/{name}/" in f"/{rel.parent.as_posix()}/"


def _scan(project, rule, lexer, table, rel, src, found, known):
    line_of = lambda pos: src.count("\n", 0, pos) + 1
    lines = src.split("\n")
    ignored = lambda pos: "l10n-ignore" in lines[line_of(pos) - 1]
    where = lambda pos: f"{rel}:{line_of(pos)}"

    def key(text, pos):
        if text:
            found.keys.setdefault((table, text), []).append(where(pos))

    def hard(text, pos, dynamic=False):
        if text.strip() and looks_like_text(text, rule, project.source_locale) and not ignored(pos):
            found.hardcoded.append((where(pos), text, dynamic))

    for path in rule.get("json_paths", []):
        try:
            data = json.loads(src)
        except ValueError as exc:
            raise L10nError(f"{rel}: {exc}") from None
        for text in _json_values(data, path):
            at = src.find(json.dumps(text, ensure_ascii=False))
            key(text, max(at, 0))
    for field_name, action in (("key_patterns", key), ("text_patterns", hard)):
        for pattern in rule.get(field_name, []):
            for match in re.finditer(pattern, src, re.M):
                action(unescape(match[1]), match.start(1))
    if not lexer:
        return
    literals, mask = lex(src, lexer)
    used = set()
    for name, index in _calls(rule.get("calls", [])):
        for match in re.finditer(rf"(?<!\w)(?:{name})\s*\(", mask):
            spans, _ = _arguments(mask, match.end() - 1)
            if index >= len(spans):
                continue
            low, high = spans[index]
            inside = [x for x in literals if low <= x.start < high and _is_result(mask, low, x)]
            if not inside:
                continue  # a variable, a declaration or another call; nothing to read here
            used.update(x.start for x in inside)
            if "+" not in mask[low:high] and not any(x.dynamic for x in inside):
                for literal in inside:  # usually one; several in cond ? "a" : "b", a switch or a list lookup
                    key(literal.text, literal.start)
            elif not ignored(low):
                found.dynamic.append((where(inside[0].start), " ".join(src[low:high].split())[:80]))
    quiet = []
    for name, _ in _calls(rule.get("ignore_calls", [])):
        for match in re.finditer(rf"(?<!\w)(?:{name})\s*\(", mask):
            quiet.append((match.start(), _arguments(mask, match.end() - 1)[1]))
    for literal in literals:
        if literal.start in used or any(a <= literal.start < b for a, b in quiet):
            continue
        if not literal.dynamic and (table, literal.text) in known:
            key(literal.text, literal.start)
        else:
            hard(literal.text, literal.start, literal.dynamic)


def _is_result(mask, low, literal):
    """False for literals that only feed a comparison, a case label or a nested call."""
    before, after = mask[low:literal.start].rstrip(" \t\r\n@$&^"), mask[literal.end:literal.end + 20].lstrip()
    if before.endswith(("==", "!=")) or after.startswith(("==", "!=", "=>")):
        return False
    return before.count("(") <= before.count(")")


def _json_values(data, path):
    """Follow a path like items[].name or *.title."""
    nodes = [data]
    for part in filter(None, re.split(r"\.|(\[\])", path)):
        step = []
        for node in nodes:
            if part == "[]" and isinstance(node, list):
                step += node
            elif part == "*" and isinstance(node, dict):
                step += node.values()
            elif isinstance(node, dict) and part in node:
                step.append(node[part])
        nodes = step
    return [n for n in nodes if isinstance(n, str) and n]
