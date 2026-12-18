"""The config file and everything it points to: tables, glossary, context notes and the state file."""
import contextlib
import csv
import hashlib
import json
import os
import re
import tempfile
import time
from pathlib import Path
from typing import NamedTuple

from . import L10nError, text as T
from .adapters import CONTEXT, Parsed, get_adapter
from .fonts import FontSet

CONFIG_NAME = "l10n.config.json"
DEFAULTS = {
    "source_locale": "en",
    "locales": [],
    "key_mode": "id",
    "format": "flat-json",
    "format_options": {},
    "files": "locales/{locale}.json",
    "source_file": None,
    "key_context_separator": None,
    "glossary": None,
    "context": None,
    "context_rules": [],
    "state": "l10n.state.json",
    "work_dir": "l10n-work",
    "placeholders": ["brace", "printf"],
    "tags": ["angle"],
    "structure_chars": [],
    "plural_suffixes": False,
    "allow_empty": [],
    "samples": {},
    "default_sample": "88888",
    "fonts": {},
    "expansion": {"ratio": 1.4, "extra": 2.0, "short": 8.0},
    "style": {},
    "voices": {},
    "locale_rules": {},
    "severity": {},
    "allow": [],
    "extract": [],
    "pseudo_locale": "qps-ploc",
}
STARTERS = {
    "glossary": "source,locale,target,accept,avoid,status,note\n",
    "context": "key,where,speaker,max_width,lines,max_chars,tags,note\n",
}
CATEGORIES = ("zero", "one", "two", "few", "many", "other")


class Ref(NamedTuple):
    table: str
    key: str


class Expected(NamedTuple):
    """A string a locale should have."""
    source: str
    category: str | None  # plural category, or None
    base: str             # key without its plural part
    identity: str         # what state and change tracking remember


def digest(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:12]


def show(text, limit=70):
    text = text.replace(CONTEXT, "|").replace("\n", "\\n")
    return text if len(text) <= limit else text[:limit - 1] + "…"


class Project:
    def __init__(self, config_path):
        self.config_path = Path(config_path).resolve()
        self.root = self.config_path.parent
        try:
            given = json.loads(self.config_path.read_text(encoding="utf-8-sig"))
        except OSError as exc:
            raise L10nError(f"cannot read config: {exc}") from None
        except ValueError as exc:
            raise L10nError(f"{self.config_path.name}: {exc}") from None
        unknown = [k for k in given if k not in DEFAULTS and not k.startswith("_")]
        if unknown:
            raise L10nError(f"{self.config_path.name}: unknown setting(s) {', '.join(unknown)}")
        self.config = {**DEFAULTS, **given}
        self.source_locale = self["source_locale"]
        if self["key_mode"] not in ("id", "source"):
            raise L10nError('key_mode must be "id" or "source"')
        for style in self["placeholders"]:
            if style not in T.STYLES:
                raise L10nError(f"unknown placeholder style '{style}'; use {', '.join(T.STYLES)}")
        files = self["files"]
        self.files = files if isinstance(files, dict) else {"main": files}
        options = {**self["format_options"], "source_locale": self.source_locale}
        self.adapter = get_adapter(self.root, self["format"], options)
        for name in ("expansion",):
            self.config[name] = {**DEFAULTS[name], **self.config[name]}
        self._fonts, self._glossary, self._context = {}, None, None

    def __getitem__(self, name):
        return self.config[name]

    @property
    def locales(self):
        return [loc for loc in self["locales"] if loc != self.source_locale]

    def check_locale(self, locale):
        if locale not in self.locales:
            raise L10nError(f"'{locale}' is not a target locale in {self.config_path.name} ({', '.join(self.locales) or 'none'})")

    def label(self, ref):
        key = show(ref.key)
        return key if len(self.files) == 1 else f"{ref.table}:{key}"

    # ------------------------------------------------------------- tables

    def path(self, table, locale):
        template = self.files[table]
        if locale == self.source_locale and self["source_file"]:
            override = self["source_file"]
            template = override.get(table, template) if isinstance(override, dict) else override
        return self.root / template.replace("{locale}", locale)

    def read(self, table, locale, may_be_absent=False):
        path = self.path(table, locale)
        if not path.is_file():
            if locale == self.source_locale and not may_be_absent:
                hint = "; create it with: extract --write" if self["key_mode"] == "source" else ""
                raise L10nError(f"source table not found: {path}{hint}")
            return Parsed()
        try:
            return self.adapter.parse(_read_text(path)[0], locale)
        except L10nError as exc:
            raise L10nError(f"{path.relative_to(self.root)}: {exc}") from None

    def load(self, locale, may_be_absent=False):
        """Return {table: Parsed}."""
        return {table: self.read(table, locale, may_be_absent) for table in self.files}

    def update(self, table, locale, changes, removals=()):
        """Apply changes to one file. Call inside mutex(); the file is read again right here."""
        path = self.path(table, locale)
        text, bom, crlf = _read_text(path) if path.is_file() else ("", False, False)
        source = self.read(table, self.source_locale) if locale != self.source_locale else None
        new = self.adapter.render(text, locale, changes, removals, source)
        again = self.adapter.parse(new, locale).entries
        lost = [k for k, v in changes.items() if again.get(k) != v]
        kept = [k for k, v in self.adapter.parse(text, locale).entries.items()
                if k not in changes and k not in removals and again.get(k) != v]
        if lost or kept:
            raise L10nError(f"{path.name}: the adapter would damage {show((lost + kept)[0])}; nothing written")
        _write_text(path, new, bom, crlf)

    @contextlib.contextmanager
    def mutex(self, timeout=30):
        """Only one writer at a time, across processes and agents."""
        path = self.root / (self["state"] + ".lock")
        deadline = time.monotonic() + timeout
        while True:
            try:
                handle = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
                break
            except FileExistsError:
                if time.monotonic() > deadline:
                    raise L10nError(f"another writer holds {path.name}. If none is running, delete that file") from None
                time.sleep(0.05)
        try:
            os.write(handle, str(os.getpid()).encode())
            os.close(handle)
            yield
        finally:
            path.unlink(missing_ok=True)

    # ----------------------------------------------------- what is expected

    def expected(self, source, target, locale):
        """Return {Ref: Expected} for a locale, with plural forms adapted to that language."""
        out = {}
        for table, parsed in source.items():
            groups = self._plural_groups(parsed)
            members, done = {}, set()
            for key, (base, category) in groups.items():
                members.setdefault(base, {})[category] = parsed.entries[key]
            for key, value in parsed.entries.items():
                if key not in groups:
                    if value:
                        out[Ref(table, key)] = Expected(value, None, key, value)
                    continue
                base = groups[key][0]
                if base in done:
                    continue
                done.add(base)
                forms = {category: text for category, text in members[base].items() if text}
                if not forms:
                    continue
                general = forms.get("other") or list(forms.values())[-1]
                identity = "\n".join(forms.values())
                wanted = self._wanted(table, target, locale, forms)
                for category in wanted:
                    name = f"{base}[{category}]" if parsed.plurals else f"{base}_{category}"
                    # A language with one form uses it for every number, so translate the general text.
                    text = general if len(wanted) == 1 else forms.get(category, general)
                    out[Ref(table, name)] = Expected(text, category, base, identity)
        return out

    def _plural_groups(self, parsed):
        """Return {key: (base, category)}."""
        if parsed.plurals:
            return parsed.plurals
        if not self["plural_suffixes"]:
            return {}
        groups = {}
        for key in parsed.entries:
            base, _, category = key.rpartition("_")
            if base and category in CATEGORIES and f"{base}_other" in parsed.entries:
                groups[key] = (base, category)
        return groups

    def _wanted(self, table, target, locale, forms):
        declared = target[table].categories if target and table in target else None
        if declared:
            return declared
        if any(c.isdigit() for c in forms):
            known = T.plural_categories(locale)
            return [str(i) for i in range(len(known[0]))] if known else sorted(forms)
        known = T.plural_categories(locale)
        return list(known[0]) if known else list(forms)

    def optional_plural(self, ref, expected):
        """True when an extra key is a legal but not required plural form, like _other in Russian."""
        if not self["plural_suffixes"]:
            return False
        base, _, category = ref.key.rpartition("_")
        return category in CATEGORIES and any(r.table == ref.table and e.base == base and e.category for r, e in expected.items())

    def may_be_empty(self, ref, source):
        return any(re.search(p, ref.key) or re.search(p, source) for p in self["allow_empty"])

    def needs_translation(self, ref, source, parsed):
        """Whether an absent or empty translation is a real gap."""
        if ref.key in parsed.entries and self.may_be_empty(ref, source):
            return False
        if self["key_mode"] == "source":  # the game falls back to the source text, which is right for "{0} / {1}"
            return T.has_letters(T.placeholders(T.strip_tags(source, self["tags"]), self["placeholders"])[1])
        return True

    # ----------------------------------------------------------- side files

    @property
    def glossary(self):
        """Rows of the glossary CSV: source, locale, target, accept, avoid, status, note."""
        if self._glossary is None:
            self._glossary = []
            for row in self._csv(self["glossary"], ("source", "locale", "target")):
                self._glossary.append({
                    "sources": _split(row["source"]), "locale": row["locale"] or "*",
                    "target": row["target"], "accept": _split(row.get("accept")), "avoid": _split(row.get("avoid")),
                    "draft": (row.get("status") or "").strip().lower() == "draft", "note": row.get("note") or "",
                })
        return self._glossary

    def context(self, ref, notes=None):
        """Merge context for one string: config rules first, then the CSV, then notes in the table itself."""
        if self._context is None:
            exact, patterns = {}, [(re.compile(r["key"]), {k: v for k, v in r.items() if k != "key"}) for r in self["context_rules"]]
            for row in self._csv(self["context"], ("key",)):
                key, values = row["key"], {k: v for k, v in row.items() if k and k != "key" and v not in (None, "")}
                if "*" in key:
                    patterns.append((re.compile(".*".join(map(re.escape, key.split("*"))) + r"\Z", re.S), values))
                else:
                    exact.setdefault(key, {}).update(values)
            self._context = exact, patterns
        exact, patterns = self._context
        merged = {}
        for pattern, values in patterns:
            if pattern.match(ref.key):
                merged.update(values)
        merged.update(exact.get(ref.key, {}))
        if notes:
            merged["note"] = "; ".join(x for x in (merged.get("note"), notes) if x)
        for name in ("max_width", "max_chars", "lines"):
            if name in merged:
                try:
                    merged[name] = float(merged[name]) if name == "max_width" else int(merged[name])
                except ValueError:
                    raise L10nError(f"context for '{show(ref.key)}': {name} must be a number") from None
        return merged

    def _csv(self, rel, required):
        if not rel:
            return []
        path = self.root / rel
        if not path.is_file():
            kind = "glossary" if "source" in required else "context"
            raise L10nError(f"{kind} file not found: {path}. Create it with this first line: {STARTERS[kind].strip()}")
        with path.open(encoding="utf-8-sig", newline="") as handle:
            reader = csv.DictReader(handle)
            absent = [c for c in required if c not in (reader.fieldnames or [])]
            if absent:
                raise L10nError(f"{rel}: missing column(s) {', '.join(absent)}")
            return list(reader)

    def fonts(self, locale):
        """The FontSet for a locale, or None when the config names none."""
        for name in [locale] + T.locale_chain(locale)[::-1] + ["*"]:
            if name in self["fonts"]:
                if name not in self._fonts:
                    self._fonts[name] = FontSet(self.root, self["fonts"][name])
                return self._fonts[name]
        return None

    # ---------------------------------------------------------------- state

    def read_state(self):
        """{"texts": {hash: source text}, "seen": {locale: {table: {key: hash}}}}"""
        path = self.root / self["state"]
        if not path.is_file():
            return {"texts": {}, "seen": {}}
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except ValueError as exc:
            raise L10nError(f"{path.name}: {exc}") from None

    def record(self, state, locale, ref, identity):
        code = digest(identity)
        state["texts"][code] = identity
        state["seen"].setdefault(locale, {}).setdefault(ref.table, {})[ref.key] = code

    def seen(self, state, locale, ref):
        return state["seen"].get(locale, {}).get(ref.table, {}).get(ref.key)

    def write_state(self, state):
        used = {c for tables in state["seen"].values() for keys in tables.values() for c in keys.values()}
        clean = {
            "_": "Source text each translation was made from. Written by l10n.py; commit it.",
            "texts": {c: state["texts"][c] for c in sorted(used)},
            "seen": {loc: {t: dict(sorted(k.items())) for t, k in sorted(tables.items())}
                     for loc, tables in sorted(state["seen"].items())},
        }
        _write_text(self.root / self["state"], json.dumps(clean, ensure_ascii=False, indent=1) + "\n", False, False)


def _split(cell):
    return [part.strip() for part in (cell or "").split("|") if part.strip()]


def _read_text(path):
    """Return (text with \\n line ends, had a BOM, used CRLF)."""
    data = path.read_bytes()
    bom = data.startswith(b"\xef\xbb\xbf")
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise L10nError(f"{path.name}: not UTF-8 ({exc.reason} at byte {exc.start})") from None
    crlf = "\r\n" in text
    return text.replace("\r\n", "\n"), bom, crlf


def _write_text(path, text, bom, crlf):
    """Replace the file in one step, so a crash or a reader never sees half of it."""
    path.parent.mkdir(parents=True, exist_ok=True)
    data = text.replace("\n", "\r\n") if crlf else text
    handle, temp = tempfile.mkstemp(dir=path.parent, prefix=".l10n-")
    try:
        with os.fdopen(handle, "wb") as out:
            out.write((b"\xef\xbb\xbf" if bom else b"") + data.encode("utf-8"))
        os.chmod(temp, path.stat().st_mode & 0o777 if path.exists() else 0o644)
        os.replace(temp, path)
    except BaseException:
        Path(temp).unlink(missing_ok=True)
        raise


def find_config(start):
    for folder in [start, *start.parents]:
        if (folder / CONFIG_NAME).is_file():
            return folder / CONFIG_NAME
    raise L10nError(f"no {CONFIG_NAME} here or above; create one with: l10n.py init --preset unity-csharp --write")
