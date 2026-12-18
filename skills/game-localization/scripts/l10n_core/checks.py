"""Every check. A check never edits anything; it returns findings."""
import functools
import json
import re
from dataclasses import asdict, dataclass

from . import text as T
from .project import Ref, digest, show
from .width import line_width, wrap

SEVERITY = {
    # whole tables
    "missing": "error", "extra": "warning", "stale": "warning", "file": "error",
    # one string
    "untranslated": "warning", "leftover-script": "error", "leftover-words": "warning",
    "placeholder": "error", "placeholder-order": "error", "placeholder-format": "warning",
    "tag": "error", "structure": "error", "line-break": "warning", "edge-space": "warning",
    "plural-forms": "error", "bad-char": "error", "glyph": "error",
    "glossary": "error", "glossary-avoid": "error", "locale-rule": "warning",
    "overflow": "error", "overflow-near": "warning", "overflow-risk": "info",
    # strings compared with each other
    "inconsistent": "info", "same-target": "info",
}
LEVELS = ("info", "warning", "error")


@dataclass
class Finding:
    check: str
    severity: str
    locale: str
    table: str
    key: str
    message: str
    source: str = ""
    target: str = ""

    def as_dict(self):
        return asdict(self)


class Checker:
    def __init__(self, project, locale):
        self.project, self.locale = project, locale
        self.fonts = project.fonts(locale)
        self.styles = project["placeholders"]
        self.icu = "icu" in self.styles
        self.flat_styles = [s for s in self.styles if s != "icu"] + (["brace"] if self.icu and "brace" not in self.styles else [])
        self.rules = _locale_rules(project, locale)
        self.allow = [(a.get("check"), a.get("locale"), re.compile(a.get("key", "")), re.compile(a.get("source", "")))
                      for a in project["allow"]]

    def _finding(self, check, ref, message, source="", target="", severity=None):
        severity = self.project["severity"].get(check, severity or SEVERITY[check])
        if severity == "off":
            return None
        for name, locale, key, text in self.allow:
            if name in (None, check) and locale in (None, self.locale) and key.search(ref.key) and text.search(source):
                return None
        return Finding(check, severity, self.locale, ref.table, ref.key, message, source, target)

    # ------------------------------------------------------------ one string

    def check_text(self, ref, expected, value, notes=None):
        """All findings for one translation."""
        source, out = expected.source, []

        def add(check, message, severity=None):
            finding = self._finding(check, ref, message, source, value, severity)
            if finding:
                out.append(finding)

        self._placeholders(expected, value, add)
        self._tags(source, value, add)
        self._shape(source, value, add)
        self._leftovers(source, value, add)
        self._glossary(source, value, add)
        for rule_id, pattern, message, severity in self.rules:
            if pattern.search(value):
                add("locale-rule", f"{rule_id}: {message}", severity)
        if self.fonts:
            absent = self.fonts.missing(T.strip_tags(value, self.project["tags"]))
            if absent:
                add("glyph", "font has no " + " ".join(f"{c} (U+{ord(c):04X})" for c in absent[:20]))
        self._overflow(ref, source, value, notes, add)
        return out

    def _placeholders(self, expected, value, add):
        source = expected.source
        if self.icu:
            try:
                before = T.parse_icu(source)
            except T.IcuError:
                before = None
            if before is not None:
                return self._icu(before, value, add)
        a, rest_a = T.placeholders(source, self.flat_styles)
        b, rest_b = T.placeholders(value, self.flat_styles)
        lost, added = T.bag_diff([t.name for t in a], [t.name for t in b])
        names_a, names_b = {t.name for t in a}, {t.name for t in b}
        if expected.category and len(lost) == 1 and not added:
            numbers = T.plural_examples(self.locale, expected.category)
            if len(numbers) > 1 and expected.category in ("zero", "one", "two", "0"):
                add("placeholder", f"missing {lost[0]}; in {self.locale} this form is also used for {', '.join(map(str, numbers[1:4]))}")
            if len(numbers) == 1 or expected.category in ("zero", "one", "two", "0"):
                lost = []  # "One coin" may drop the number where the form means exactly one number
        if lost or added:
            only_count = names_a == names_b and not any(n.startswith("%") for n in lost + added)
            parts = (["missing " + ", ".join(lost)] if lost else []) + (["unexpected " + ", ".join(added)] if added else [])
            add("placeholder", "; ".join(parts), "warning" if only_count else None)
        else:
            order_a = [t.name for t in a if t.ordered]
            if order_a != [t.name for t in b if t.ordered] and len(order_a) == len([t for t in b if t.ordered]):
                add("placeholder-order", "unnumbered placeholders changed order, so each gets the wrong value; keep the order or number them")
            specs_lost, specs_added = T.bag_diff([(t.name, t.spec) for t in a], [(t.name, t.spec) for t in b])
            if specs_lost and specs_added:
                add("placeholder-format", f"format changed: {specs_lost[0][0]} '{specs_lost[0][1]}' became '{specs_added[0][1]}'")
        if any(s in self.flat_styles for s in ("brace", "double-brace")):
            for brace in "{}":
                if rest_b.count(brace) > rest_a.count(brace):
                    add("placeholder", f"stray '{brace}'; many formatters throw on it")
                    break

    def _icu(self, before, value, add):
        try:
            after = T.parse_icu(value)
        except T.IcuError as exc:
            return add("placeholder", f"broken ICU message: {exc}")
        names_a, names_b = T.icu_names(before), T.icu_names(after)
        if names_a != names_b:
            parts = [f"missing {{{n}}}" for n in sorted(names_a - names_b)] + [f"unexpected {{{n}}}" for n in sorted(names_b - names_a)]
            add("placeholder", "; ".join(parts))
        selects = {name: set(keys) for name, kind, keys in T.icu_choices(before) if kind == "select"}
        known = T.plural_categories(self.locale)
        for name, kind, keys in T.icu_choices(after):
            if "other" not in keys:
                add("plural-forms", f"{{{name}}} has no 'other' branch")
            if kind == "select" and name in selects and set(keys) != selects[name]:
                add("placeholder", f"{{{name}}} must keep the choices {', '.join(sorted(selects[name]))}")
            if kind == "plural" and known:
                words = {k for k in keys if not k.startswith("=")}
                absent = [c for c in known[0] if c not in words]
                foreign = sorted(words - set(known[0]) - set(known[1]) - {"other"})
                if absent:
                    add("plural-forms", f"{{{name}}} needs {', '.join(absent)} in {self.locale}")
                if foreign:
                    add("plural-forms", f"{self.locale} never uses {', '.join(foreign)}", "warning")
        return None

    def _tags(self, source, value, add):
        styles = self.project["tags"]
        lost, added = T.bag_diff([t[0] for t in T.tags(source, styles)], [t[0] for t in T.tags(value, styles)])
        if lost or added:
            parts = (["missing " + " ".join(lost)] if lost else []) + (["unexpected " + " ".join(added)] if added else [])
            add("tag", "; ".join(parts))
        elif not T.nesting_error(source, styles):
            problem = T.nesting_error(value, styles)
            if problem:
                add("tag", problem)

    def _shape(self, source, value, add):
        for mark in self.project["structure_chars"]:
            if source.count(mark) != value.count(mark):
                add("structure", f"'{mark}' appears {source.count(mark)} time(s) in the source, {value.count(mark)} here")
        for mark, name in (("\n", "line break"), ("\\n", "written \\n")):
            if source.count(mark) != value.count(mark):
                add("line-break", f"{name}: {source.count(mark)} in the source, {value.count(mark)} here")
        spaced = not T.scripts_of(self.locale) & {"Han", "Kana"}  # Chinese and Japanese rarely need the space
        for edge, name in ((0, "starts"), (-1, "ends")):
            if spaced and source and value and source[edge].isspace() != value[edge].isspace():
                add("edge-space", f"only one of the two {name} with a space")
        bad = sorted({f"U+{ord(c):04X}" for c in value if c in "\ufffd\ufeff" or ord(c) < 32 and c not in "\n\t"})
        if bad:
            add("bad-char", "broken or invisible character " + " ".join(bad))

    def _plain(self, text):
        """Text without tags, placeholders or known do-not-translate terms."""
        text = T.strip_tags(text, self.project["tags"])
        if self.icu:
            text = T.icu_longest(text)
        text = T.placeholders(text, self.flat_styles)[1].replace("\0", " ")
        for term in self.project.glossary:
            if term["locale"] in T.locale_chain(self.locale) + ["*"]:
                for word in [term["target"], *term["accept"]]:
                    if word and word in term["sources"]:
                        text = text.replace(word, " ")
        return text

    def _leftovers(self, source, value, add):
        plain_source, plain = self._plain(source), self._plain(value)
        if source == value:
            if T.has_letters(plain):
                add("untranslated", "same as the source")
            return
        ours = T.scripts_of(self.locale)
        theirs = T.scripts_of(self.project.source_locale) - ours - {"Latin"}
        left = "".join(dict.fromkeys(c for c in plain if T.script(c) in theirs))
        if left:
            add("leftover-script", f"source-language characters left: {left[:20]}")
        elif "Latin" in T.scripts_of(self.project.source_locale):
            words, text = re.findall(r"[^\W\d_]+(?:['’][^\W\d_]+)*", plain_source), " ".join(re.findall(r"[^\W\d_]+(?:['’][^\W\d_]+)*", plain))
            need = 4 if "Latin" in ours else 3
            for i in range(len(words) - need + 1):
                run = " ".join(words[i:i + need])
                if re.search(rf"\b{re.escape(run)}\b", text):
                    add("leftover-words", f"source words left: {run}")
                    break

    def _glossary(self, source, value, add):
        for term in match_terms(self.project, self.locale, source):
            soft = "warning" if term["draft"] else None
            for wrong in term["avoid"]:
                if _term_pattern(wrong).search(value):
                    add("glossary-avoid", f"'{wrong}' is ruled out for '{term['sources'][0]}'; use '{term['target']}'", soft)
            if term["target"] and not any(_contains(value, word) for word in [term["target"], *term["accept"]]):
                add("glossary", f"'{term['sources'][0]}' should be '{term['target']}'", soft)

    # ------------------------------------------------------------------ width

    def sample(self, text):
        """Text as a player would see it: tags gone, placeholders filled with long sample values."""
        text = T.strip_tags(text, self.project["tags"]).replace("\\n", "\n")
        if self.icu:
            text = T.icu_longest(text)
        tokens, _ = T.placeholders(text, self.flat_styles)
        samples = self.project["samples"]
        for token in reversed(tokens):
            name = token.name.strip("{}$%")
            text = text[:token.start] + str(samples.get(name, self.project["default_sample"])) + text[token.end:]
        return text.replace("%%", "%") if "printf" in self.styles else text

    def _overflow(self, ref, source, value, notes, add):
        context, shown = self.project.context(ref, notes), self.sample(value)
        lines, fits = context.get("lines", 1), True
        if "max_width" in context:
            limit = context["max_width"]
            widths = wrap(shown, limit if lines > 1 else 1e9, self.fonts)
            widest = max(widths)
            if len(widths) > lines or widest > limit:
                fits = False
                what = f"{len(widths)} lines, room for {lines}" if len(widths) > lines else f"{widest:.1f} em wide"
                add("overflow", f"about {what}; the box is {limit:g} em wide")
            elif widest > 0.9 * limit and lines == 1:
                fits = False
                add("overflow-near", f"about {widest:.1f} of {limit:g} em; check on the real screen")
        if "max_chars" in context and len(shown) > context["max_chars"]:
            fits = False
            add("overflow", f"{len(shown)} characters, limit {context['max_chars']}")
        if fits and "max_width" not in context and "max_chars" not in context:
            before, after = line_width(self.sample(source)), line_width(shown, self.fonts)
            growth = self.project["expansion"]
            if before <= growth["short"] and after > before * growth["ratio"] + growth["extra"]:
                add("overflow-risk", f"{after / max(before, 0.1):.1f}x the source width ({before:.1f} to {after:.1f} em) and no limit is known")

    # ----------------------------------------------------------- whole locale

    def run(self, source, target, state):
        """Check one locale. `source` and `target` are {table: Parsed}."""
        project, out = self.project, []
        expected = project.expected(source, target, self.locale)

        def add(check, ref, message, *texts, severity=None):
            finding = self._finding(check, ref, message, *texts, severity=severity)
            if finding:
                out.append(finding)

        for table in project.files:
            for where, parsed in ((project.source_locale, source[table]), (self.locale, target[table])):
                for key, message in parsed.problems:
                    if where == self.locale or self.locale == project.locales[0]:
                        add("file", Ref(table, key), f"{where}: {message}")
            for key, value in target[table].entries.items():
                ref = Ref(table, key)
                if value and ref not in expected:
                    if project.optional_plural(ref, expected):
                        known = T.plural_categories(self.locale)
                        category = key.rpartition("_")[2]
                        if known and category not in known[1]:
                            add("plural-forms", ref, f"{self.locale} never uses '{category}'", "", value, severity="warning")
                        continue
                    add("extra", ref, "not in the source table", "", value)
        done = {}
        for ref, want in expected.items():
            parsed = target[ref.table]
            value = parsed.entries.get(ref.key, "")
            if not value:
                if project.needs_translation(ref, want.source, parsed):
                    form = f"plural form '{want.category}' " if want.category else ""
                    add("missing", ref, f"{form}has no translation", want.source)
                continue
            if self.is_stale(ref, want, parsed, state):
                add("stale", ref, "the source changed after this was translated", want.source, value)
            notes = source[ref.table].notes.get(ref.key)
            out.extend(self.check_text(ref, want, value, notes))
            if not want.category:
                done[ref] = (want.source, value)
        out.extend(self._compare(done))
        return out

    def is_stale(self, ref, want, parsed, state):
        if ref.key in parsed.fuzzy:
            return True
        seen = self.project.seen(state, self.locale, ref)
        return seen is not None and seen != digest(want.identity)

    def _compare(self, done):
        by_source, by_target = {}, {}
        for ref, (source, value) in done.items():
            by_source.setdefault(source, {}).setdefault(value, ref)
            by_target.setdefault(value, {}).setdefault(source, ref)
        for source, values in by_source.items():
            if len(values) > 1 and self.project["key_mode"] == "id":  # with source keys, a second key is a second meaning
                ref = list(values.values())[-1]
                finding = self._finding("inconsistent", ref, "one source, several translations: " + " / ".join(show(v, 30) for v in values), source)
                if finding:
                    yield finding
        for value, sources in by_target.items():
            if len({s.casefold() for s in sources}) > 1 and T.has_letters(value) and line_width(value) <= 15:
                ref = list(sources.values())[-1]
                finding = self._finding("same-target", ref, "players cannot tell these apart: " + " / ".join(show(s, 30) for s in sources), "", value)
                if finding:
                    yield finding


# ------------------------------------------------------------------- glossary

@functools.lru_cache(maxsize=4096)
def _term_pattern(term):
    """Whole words for alphabets, substring for scripts without spaces. An upper-case letter makes it case-sensitive."""
    edge = all(T.script(c) not in ("Han", "Kana", "Hangul", "Thai") for c in term)
    body = re.escape(term)
    if edge:
        body = (r"(?<!\w)" if re.match(r"\w", term) else "") + body + (r"(?!\w)" if re.search(r"\w$", term) else "")
    return re.compile(body, 0 if term != term.lower() else re.I)


def _contains(text, word):
    """Substring, because translations inflect and compound."""
    return word.casefold() in text.casefold()


def match_terms(project, locale, source):
    """Glossary rows that apply to this source text. The longest term wins where terms overlap."""
    chain = T.locale_chain(locale) + ["*"]
    candidates = [(word, term) for term in project.glossary if term["locale"] in chain for word in term["sources"]]
    found, text = [], source
    for word, term in sorted(candidates, key=lambda c: -len(c[0])):
        short = len(word) == 1 and T.script(word) in ("Han", "Kana", "Hangul")
        if short and source.strip() != word:
            continue  # one syllable matches inside too many other words
        hit = _term_pattern(word).search(text)
        if hit:
            if term not in found:
                found.append(term)
            text = _term_pattern(word).sub("\0", text)
    return found


def _locale_rules(project, locale):
    built_in = json.loads((T.DATA / "locale_rules.json").read_text(encoding="utf-8"))
    rules = []
    for name in T.locale_chain(locale):
        for rule in built_in.get(name, []) + project["locale_rules"].get(name, []):
            rules = [r for r in rules if r[0] != rule["id"]]  # a project rule with the same id replaces ours
            if rule.get("severity") != "off":
                rules.append((rule["id"], re.compile(rule["pattern"]), rule.get("message", ""), rule.get("severity")))
    return rules
