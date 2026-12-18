"""File formats. An adapter turns file text into a table and back; it never touches the disk.

To add a format, subclass Adapter in your own file, set ADAPTER = YourClass at the end, and put the
path in the config: "format": "./tools/my_adapter.py". See references/adapters.md.
"""
import csv
import importlib.util
import io
import json
import re

from . import L10nError


class Parsed:
    """What an adapter read for one locale."""

    def __init__(self):
        self.entries = {}     # key -> text, in file order
        self.notes = {}       # key -> comment for translators
        self.problems = []    # (key, message) pairs, for example duplicate keys
        self.fuzzy = set()    # keys the file itself marks as needing review
        self.previous = {}    # key -> the source text a fuzzy entry was translated from
        self.plurals = {}     # key -> (base key, plural category)
        self.categories = None  # plural categories this file declares, or None
        self.raw = None       # anything the adapter wants to see again in render()


class Adapter:
    name = ""

    def __init__(self, options=None):
        self.options = options or {}

    def parse(self, text, locale):
        raise NotImplementedError

    def render(self, text, locale, changes, removals=(), source=None):
        """Return new file text with `changes` (key -> text) applied and `removals` dropped.

        Every other entry must survive untouched and in place. `text` is "" for a new file and
        `source` is the parsed source table.
        """
        raise NotImplementedError


# ------------------------------------------------------------------------ JSON

def _load_json(text, problems):
    def pairs(items):
        seen = {}
        for key, value in items:
            if key in seen:
                problems.append((key, "key appears twice in one object; the last one wins"))
            seen[key] = value
        return seen
    try:
        data = json.loads(text or "{}", object_pairs_hook=pairs)
    except ValueError as exc:
        raise L10nError(f"not valid JSON: {exc}") from None
    if not isinstance(data, dict):
        raise L10nError("the top level must be a JSON object")
    return data


def _dump_json(data, old):
    """Write with the indentation the file already had."""
    match = re.search(r"\{\n([ \t]+)", old)
    if not match and old.strip() not in ("", "{}"):
        out = json.dumps(data, ensure_ascii=False, separators=(",", ":") if '":"' in old else None)
    else:
        unit = match[1] if match else "  "
        out = json.dumps(data, ensure_ascii=False, indent="\t" if "\t" in unit else len(unit))
    return out + ("\n" if old.endswith("\n") or not old else "")


CONTEXT = "\x04"  # joins a context to a key, the way gettext does it


class FlatJson(Adapter):
    """{"key": "text"}. Keys are taken literally, so they may contain dots or whole sentences."""
    name = "flat-json"

    def parse(self, text, locale):
        parsed = Parsed()
        for key, value in _load_json(text, parsed.problems).items():
            if isinstance(value, str):
                parsed.entries[key] = value
            elif isinstance(value, (dict, list)):
                raise L10nError(f"'{key}' is nested; use the nested-json format")
            else:
                parsed.problems.append((key, "value is not text; ignored"))
        return parsed

    def render(self, text, locale, changes, removals=(), source=None):
        data = _load_json(text, [])
        data.update(changes)
        for key in removals:
            data.pop(key, None)
        return _dump_json(data, text)


class NestedJson(Adapter):
    """Objects and lists of any depth. Paths look like menu.start and tips[0]."""
    name = "nested-json"

    @staticmethod
    def _escape(part):
        return re.sub(r"([.\[\]\\])", r"\\\1", part)

    @staticmethod
    def _split(path):
        parts = []
        for match in re.finditer(r"\[(\d+)\]|((?:\\.|[^.\[\]\\])+)|(?<=\.)(?=\.|$)|^(?=\.)", path):
            parts.append(int(match[1]) if match[1] is not None else re.sub(r"\\(.)", r"\1", match[2] or ""))
        return parts

    def parse(self, text, locale):
        parsed = Parsed()

        def walk(node, path):
            if isinstance(node, str):
                parsed.entries[path] = node
            elif isinstance(node, dict):
                for key, value in node.items():
                    walk(value, f"{path}.{self._escape(key)}" if path else self._escape(key))
            elif isinstance(node, list):
                for i, value in enumerate(node):
                    walk(value, f"{path}[{i}]")

        walk(_load_json(text, parsed.problems), "")
        return parsed

    def render(self, text, locale, changes, removals=(), source=None):
        data = _load_json(text, [])
        for path, value in changes.items():
            parts = self._split(path)
            node = data
            for part, following in zip(parts, parts[1:] + [None]):
                last = following is None
                fresh = value if last else [] if isinstance(following, int) else {}
                if isinstance(part, int):
                    if not isinstance(node, list):
                        raise L10nError(f"'{path}': the target file has no list there")
                    while len(node) <= part:
                        node.append("" if last else type(fresh)())
                    if last:
                        node[part] = value
                elif not isinstance(node, dict):
                    raise L10nError(f"'{path}': the target file has text where an object is needed")
                elif last:
                    node[part] = value
                else:
                    node.setdefault(part, fresh)
                node = None if last else node[part]
        for path in removals:
            self._remove(data, self._split(path), path)
        return _dump_json(data, text)

    @staticmethod
    def _remove(data, parts, path):
        if any(isinstance(p, int) for p in parts):
            raise L10nError(f"'{path}': removing list items would renumber the rest; edit the list by hand")
        trail, node = [], data
        for part in parts[:-1]:
            trail.append((node, part))
            node = node.get(part, {})
        node.pop(parts[-1], None)
        for parent, part in reversed(trail):
            if parent.get(part) == {}:
                del parent[part]


# ------------------------------------------------------------------------- CSV

class Csv(Adapter):
    """One column per language (Godot, Unity export), or one file per language with a value column.

    Options: key_column, columns {locale: header}, value_column, note_column, context_column, delimiter.
    Rows without a key are kept but not read, which includes the extra rows of Godot's ?plural column.
    """
    name = "csv"

    def _rows(self, text):
        return list(csv.reader(io.StringIO(text, newline=""), delimiter=self.options.get("delimiter", ",")))

    def _layout(self, header, locale):
        key_name = self.options.get("key_column")
        if key_name is None:
            key_name = next((h for h in header if h.strip().lower() in ("key", "keys", "id")), header[0] if header else "key")
        column = self.options.get("value_column") or self.options.get("columns", {}).get(locale, locale)
        return key_name, column

    def _keys(self, rows, key_at):
        """The key of each row; a context column keeps two meanings of one key apart."""
        name = self.options.get("context_column", "?context")
        at = rows[0].index(name) if name in rows[0] else None
        for row in rows:
            key = row[key_at] if key_at < len(row) else ""
            context = row[at] if at is not None and at < len(row) else ""
            yield context + CONTEXT + key if key and context else key

    def parse(self, text, locale):
        parsed, rows = Parsed(), self._rows(text)
        if not rows:
            return parsed
        header = rows[0]
        key_name, column = self._layout(header, locale)
        if key_name not in header:
            raise L10nError(f"no column named '{key_name}'")
        if column not in header:
            return parsed
        key_at, at = header.index(key_name), header.index(column)
        note_name = self.options.get("note_column")
        note_at = header.index(note_name) if note_name in header else None
        for row, key in list(zip(rows, self._keys(rows, key_at)))[1:]:
            if not key:
                continue
            if key in parsed.entries:
                parsed.problems.append((key, "key appears on two rows; the last one wins"))
            if len(row) > len(header):
                parsed.problems.append((key, "row has more cells than the header; quote text that contains the delimiter"))
            parsed.entries[key] = row[at] if at < len(row) else ""
            if note_at is not None and note_at < len(row) and row[note_at]:
                parsed.notes[key] = row[note_at]
        return parsed

    def render(self, text, locale, changes, removals=(), source=None):
        rows = self._rows(text)
        key_name, column = self._layout(rows[0] if rows else [], locale)
        if not rows:
            rows = [[key_name, column]]
        header = rows[0]
        if column not in header:
            header.append(column)
        key_at, at = header.index(key_name), header.index(column)
        left, gone = dict(changes), set(removals)
        rows = [row for row, key in zip(rows, self._keys(rows, key_at)) if row is header or key not in gone]
        for row, key in list(zip(rows, self._keys(rows, key_at)))[1:]:
            if key in changes:
                row.extend([""] * (len(header) - len(row)))
                row[at] = changes[key]
                left.pop(key, None)
        for key, value in left.items():
            if CONTEXT in key:
                raise L10nError(f"add the row for '{key.replace(CONTEXT, '|')}' to the CSV first")
            row = [""] * len(header)
            row[key_at], row[at] = key, value
            rows.append(row)
        out = io.StringIO()
        writer = csv.writer(out, delimiter=self.options.get("delimiter", ","), lineterminator="\n")
        writer.writerows(rows)
        result = out.getvalue()
        return result if not text or text.endswith("\n") else result[:-1]


# -------------------------------------------------------------------------- PO

def _unquote(text):
    return re.sub(r"\\(.)", lambda m: {"n": "\n", "t": "\t", "r": "\r"}.get(m[1], m[1]), text)


def _quote(word, text):
    def one(part):
        return '"' + part.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n").replace("\t", "\\t").replace("\r", "\\r") + '"'
    if "\n" in text[:-1]:
        return [f'{word} ""'] + [one(part) for part in text.splitlines(keepends=True)]
    return [f"{word} {one(text)}"]


class Po(Adapter):
    """gettext PO and POT. Plural forms appear as key[0], key[1] and so on."""
    name = "po"

    def _entries(self, text):
        entries, entry, field = [], None, None
        for number, line in enumerate(text.split("\n")):
            stripped = line.strip()
            if not stripped:
                field = None
                continue
            if stripped.startswith("#~"):
                field = entry = None
                continue
            starts = stripped.startswith("#") or re.match(r'(msgctxt|msgid)\s', stripped)
            if starts and (entry is None or entry["str"]):
                entry = {"comments": [], "ctxt": None, "id": "", "plural": None, "str": {}, "start": number, "end": number}
                entries.append(entry)
            if entry is None:
                raise L10nError(f"line {number + 1}: text before any msgid")
            entry["end"] = number
            if stripped.startswith("#"):
                entry["comments"].append(stripped)
                continue
            match = re.match(r'(msgctxt|msgid_plural|msgid|msgstr)(?:\[(\d+)\])?\s*"(.*)"$', stripped)
            if match:
                value = _unquote(match[3])
                field = {"msgctxt": "ctxt", "msgid": "id", "msgid_plural": "plural"}.get(match[1])
                if field:
                    entry[field] = value
                else:
                    field = int(match[2] or 0)
                    entry["str"][field] = value
            elif stripped.startswith('"') and stripped.endswith('"') and field is not None:
                value = _unquote(stripped[1:-1])
                if isinstance(field, int):
                    entry["str"][field] += value
                else:
                    entry[field] += value
            else:
                raise L10nError(f"line {number + 1}: cannot read '{stripped[:40]}'")
        return [e for e in entries if e["str"]]

    @staticmethod
    def _key(entry):
        return (entry["ctxt"] + CONTEXT if entry["ctxt"] is not None else "") + entry["id"]

    def parse(self, text, locale):
        parsed = Parsed()
        is_source = locale == self.options.get("source_locale")
        parsed.raw = {}
        for entry in self._entries(text):
            base = self._key(entry)
            if entry["id"] == "" and entry["ctxt"] is None:
                match = re.search(r"nplurals\s*=\s*(\d+)", entry["str"].get(0, ""))
                if match:
                    parsed.categories = [str(i) for i in range(int(match[1]))]
                continue
            if base in parsed.raw:
                parsed.problems.append((base, "the same msgid appears twice"))
            parsed.raw[base] = entry
            notes = [c[2:].strip() for c in entry["comments"] if c.startswith("#.")]
            fuzzy = any(c.startswith("#,") and "fuzzy" in c for c in entry["comments"])
            forms = sorted(entry["str"]) if entry["plural"] is not None else [None]
            if is_source and entry["plural"] is not None:
                forms = [0, 1]
            for form in forms:
                key = base if form is None else f"{base}[{form}]"
                value = entry["str"].get(form or 0, "")
                if is_source and not value:  # a template: the msgid is the text
                    value = entry["plural"] if form else entry["id"]
                parsed.entries[key] = value
                if form is not None:
                    parsed.plurals[key] = (base, str(form))
                if notes:
                    parsed.notes[key] = " ".join(notes)
                if fuzzy and not is_source:
                    parsed.fuzzy.add(key)
                    old = " ".join(c[2:].strip() for c in entry["comments"] if c.startswith("#|"))
                    match = re.search(r'msgid\s+((?:"(?:[^"\\]|\\.)*"\s*)+)', old)
                    if match:
                        parsed.previous[key] = _unquote("".join(re.findall(r'"((?:[^"\\]|\\.)*)"', match[1])))
        return parsed

    def render(self, text, locale, changes, removals=(), source=None):
        source_raw = source.raw if source and source.raw else {}
        by_base = {}
        for key, value in changes.items():
            base, form = key, None
            match = re.match(r"(.*)\[(\d+)\]$", key, re.S)
            if match and source_raw.get(match[1], {}).get("plural") is not None:
                base, form = match[1], int(match[2])
            by_base.setdefault(base, {})[form] = value
        gone = {key for key in removals}
        if not text:
            if any(form is not None for forms in by_base.values() for form in forms):
                raise L10nError("create the PO file first (for example with msginit) so its header states the plural forms")
            text = ('msgid ""\nmsgstr ""\n"Language: %s\\n"\n"MIME-Version: 1.0\\n"\n'
                    '"Content-Type: text/plain; charset=UTF-8\\n"\n"Content-Transfer-Encoding: 8bit\\n"\n' % locale)
        lines, edits = text.split("\n"), []
        for entry in self._entries(text):
            base = self._key(entry)
            if entry["id"] == "" and entry["ctxt"] is None:
                continue
            if base in by_base:
                edits.append((entry["start"], entry["end"], self._block(entry, by_base.pop(base))))
            elif base in gone or f"{base}[0]" in gone:
                edits.append((entry["start"], entry["end"], None))
        for start, end, block in reversed(edits):
            if block is None and end + 1 < len(lines) and not lines[end + 1].strip():
                end += 1
            lines[start:end + 1] = block or []
        out = "\n".join(lines)
        for base, forms in by_base.items():
            entry = dict(source_raw.get(base) or {"ctxt": None, "id": base, "plural": None})
            entry["comments"] = [c for c in entry.get("comments", []) if not c.startswith("#,") or "fuzzy" not in c]
            entry["str"] = {}
            out = out.rstrip("\n") + "\n\n" + "\n".join(self._block(entry, forms)) + "\n"
        return out

    @staticmethod
    def _block(entry, forms):
        lines = []
        for comment in entry["comments"]:
            if comment.startswith("#|"):
                continue  # the previous msgid no longer matters once the entry is translated
            if comment.startswith("#,"):
                flags = [f.strip() for f in comment[2:].split(",") if f.strip() not in ("", "fuzzy")]
                if not flags:
                    continue
                comment = "#, " + ", ".join(flags)
            lines.append(comment)
        if entry["ctxt"] is not None:
            lines += _quote("msgctxt", entry["ctxt"])
        lines += _quote("msgid", entry["id"])
        if entry["plural"] is None:
            return lines + _quote("msgstr", forms[None])
        lines += _quote("msgid_plural", entry["plural"])
        for form, value in sorted({**entry["str"], **forms}.items()):
            lines += _quote(f"msgstr[{form}]", value)
        return lines


# -------------------------------------------------------------------- registry

BUILT_IN = {cls.name: cls for cls in (FlatJson, NestedJson, Csv, Po)}


def get_adapter(root, spec, options):
    """`spec` is a built-in name or a path to a Python file that sets ADAPTER."""
    if spec in BUILT_IN:
        return BUILT_IN[spec](options)
    if not str(spec).endswith(".py"):
        raise L10nError(f"unknown format '{spec}'; use one of {', '.join(BUILT_IN)} or a path to an adapter .py file")
    path = (root / spec).resolve()
    if not path.is_file():
        raise L10nError(f"adapter not found: {path}")
    module_spec = importlib.util.spec_from_file_location(path.stem, path)
    module = importlib.util.module_from_spec(module_spec)
    module_spec.loader.exec_module(module)
    cls = getattr(module, "ADAPTER", None)
    if cls is None:
        raise L10nError(f"{path.name} does not set ADAPTER")
    return cls(options)
