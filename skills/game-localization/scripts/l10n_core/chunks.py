"""Split work for several translators and merge their answers without losing anyone's work.

The rule behind everything here is compare-and-swap: a chunk remembers the source text and the
translation each string had when it was handed out. An answer is written only if both are still the same.
"""
import difflib
import json
import re

from . import L10nError, text as T
from .checks import Checker, match_terms
from .project import Ref, digest, show, _write_text

FORMAT = "l10n-chunk/1"
WANT = ("missing", "stale", "untranslated", "flagged")


def _dump(path, data):
    _write_text(path, json.dumps(data, ensure_ascii=False, indent=1) + "\n", False, False)


def _load(path):
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except OSError as exc:
        raise L10nError(f"cannot read {path}: {exc.strerror}") from None
    except ValueError as exc:
        raise L10nError(f"{path.name}: not valid JSON: {exc}") from None


def renames(project, expected, target):
    """Pair translations whose source text is gone with the new text that most likely replaced it.

    Needed when the source text is the key: editing the text makes an orphan and a gap.
    """
    gone, fresh = [], []
    for table, parsed in target.items():
        gone += [Ref(table, k) for k, v in parsed.entries.items() if v and Ref(table, k) not in expected]
    for ref in expected:
        if not target[ref.table].entries.get(ref.key):
            fresh.append(ref)
    pairs = []
    for new in fresh:
        matcher = difflib.SequenceMatcher(b=new.key, autojunk=False)
        for old in gone:
            if old.table != new.table:
                continue
            matcher.set_seq1(old.key)
            if matcher.real_quick_ratio() >= 0.6 and matcher.quick_ratio() >= 0.6:
                score = matcher.ratio()
                if score >= 0.6:
                    pairs.append((score, new, old))
    out, used = {}, set()
    for score, new, old in sorted(pairs, key=lambda p: -p[0]):
        if new not in out and old not in used:
            out[new] = (old, score)
            used.add(old)
    return out


def pending(project, locale, source, target, state, include):
    """Return (expected, {Ref: reason}) for strings that need a translator."""
    expected, checker, todo = project.expected(source, target, locale), Checker(project, locale), {}
    for ref, want in expected.items():
        parsed = target[ref.table]
        value = parsed.entries.get(ref.key, "")
        if not value:
            if "missing" in include and project.needs_translation(ref, want.source, parsed):
                todo[ref] = "missing"
        elif checker.is_stale(ref, want, parsed, state):
            if "stale" in include:
                todo[ref] = "stale"
        elif "untranslated" in include and value == want.source:
            if any(f.check == "untranslated" for f in checker.check_text(ref, want, value)):
                todo[ref] = "untranslated"
        if "flagged" in include and value and ref not in todo:
            problems = [f.message for f in checker.check_text(ref, want, value, source[ref.table].notes.get(ref.key))
                        if f.severity != "info" and f.check not in ("glyph", "untranslated")]
            if problems:
                todo[ref] = "flagged: " + "; ".join(problems)
    return expected, todo


def claimed(project, locale, expected):
    """Keys already handed out in chunks whose source text is still current."""
    out = {}
    for path in sorted((project.root / project["work_dir"]).glob(f"{locale}-*.in.json")):
        for item in _load(path).get("items", []):
            ref = Ref(item["table"], item["key"])
            if ref in expected and digest(expected[ref].identity) == item["source_hash"]:
                out[ref] = path.name
    return out


def make(project, locale, include, max_chars, max_items, where, write):
    """Create chunk files. Return a summary dict. `where` maps (table, key) to code locations."""
    project.check_locale(locale)
    folder = project.root / project["work_dir"]
    source, target, state = project.load(project.source_locale), project.load(locale), project.read_state()
    expected, todo = pending(project, locale, source, target, state, include)
    taken = claimed(project, locale, expected)
    open_items = [ref for ref in todo if ref not in taken]
    old_pairs = renames(project, expected, target) if project["key_mode"] == "source" else {}
    known = {}
    for ref, want in expected.items():
        value = target[ref.table].entries.get(ref.key)
        if value and ref not in todo and not want.category:
            known.setdefault(want.source, value)

    groups, last = [], None
    for ref in open_items:  # plural forms of one string stay together
        want = expected[ref]
        mark = (ref.table, want.base) if want.category else None
        if mark and mark == last:
            groups[-1].append(ref)
        else:
            groups.append([ref])
        last = mark
    batches, size = [], 0
    for group in groups:
        length = sum(len(expected[ref].source) for ref in group)
        if not batches or size + length > max_chars or len(batches[-1]) + len(group) > max_items:
            batches.append([])
            size = 0
        batches[-1] += group
        size += length

    numbers = [int(m[1]) for p in folder.glob(f"{locale}-*.in.json") if (m := re.search(r"-(\d+)\.in\.json$", p.name))]
    number, files = max(numbers, default=0), []
    for batch in batches:
        number += 1
        name = f"{locale}-{number:03d}"
        data = _chunk(project, locale, name, batch, expected, todo, source, target, state, old_pairs, known, where)
        files.append({"file": str((folder / f"{name}.in.json").relative_to(project.root)), "items": len(batch)})
        if write:
            _dump(folder / f"{name}.in.json", data)
    return {"locale": locale, "pending": len(todo), "already_handed_out": len(todo) - len(open_items), "chunks": files, "written": write}


def _chunk(project, locale, name, batch, expected, todo, source, target, state, old_pairs, known, where):
    items, terms, speakers = [], [], set()
    for number, ref in enumerate(batch, 1):
        want = expected[ref]
        current = target[ref.table].entries.get(ref.key, "")
        item = {"id": str(number), "table": ref.table, "key": ref.key, "source": want.source, "why": todo[ref]}
        context = project.context(ref, source[ref.table].notes.get(ref.key))
        item.update({k: v for k, v in context.items() if v not in ("", None)})
        if context.get("speaker"):
            speakers.add(context["speaker"])
        used = where.get((ref.table, ref.key)) or where.get((ref.table, want.base))
        if used:
            item["used_in"] = used[:3]
        if want.category:
            examples = T.plural_examples(locale, want.category)
            item["plural"] = f"{want.category}: for numbers like {', '.join(map(str, examples))}" if examples else want.category
        if current:
            item["current"] = current
            seen = project.seen(state, locale, ref)
            if todo[ref] == "stale" and seen in state["texts"]:
                item["old_source"] = state["texts"][seen]
            elif ref.key in target[ref.table].previous:
                item["old_source"] = target[ref.table].previous[ref.key]
        elif ref in old_pairs:
            old = old_pairs[ref][0]
            item["old_source"], item["current"] = old.key, target[old.table].entries[old.key]
        if want.source in known and not current:
            item["same_text_elsewhere"] = known[want.source]
        item["source_hash"] = digest(want.identity)
        item["target_hash"] = digest(target[ref.table].entries[ref.key]) if current or ref.key in target[ref.table].entries else None
        items.append(item)
        terms += [t for t in match_terms(project, locale, want.source) if t not in terms]
    data = {
        "format": FORMAT, "chunk": name, "locale": locale, "source_locale": project.source_locale,
        "how_to_answer": f"Write {name}.out.json next to this file: "
                         '{"chunk": "%s", "translations": {"1": "..."}, "notes": {"1": "only if unsure"}}. Answer every id.' % name,
        "limits": "max_width is in em: a Chinese, Japanese or Korean character is about 1, a Latin letter about 0.55. Placeholders count "
                  "with their longest sample value. max_chars counts characters. Going over a limit gets the answer sent back.",
        "style": [s for s in (project["style"].get(n) for n in ["*", *T.locale_chain(locale)]) if s],
        "voices": {s: v for s in sorted(speakers) if (v := _voice(project, s, locale))},
        "glossary": [{k: v for k, v in {"source": t["sources"][0], "target": t["target"], "also_ok": t["accept"],
                                        "never": t["avoid"], "note": t["note"]}.items() if v} for t in terms],
        "samples": project["samples"],
        "items": items,
    }
    return {k: v for k, v in data.items() if v not in ([], {})}


def _voice(project, speaker, locale):
    voice = project["voices"].get(speaker)
    if isinstance(voice, dict):
        return " ".join(voice[n] for n in ["*", *T.locale_chain(locale)] if n in voice)
    return voice


# ----------------------------------------------------------------------- merge

def merge(project, paths, write, partial):
    """Check answers and, with `write`, store the good ones. Return a report dict."""
    answers = {}
    for path in paths:
        if not path.name.endswith(".out.json"):
            raise L10nError(f"{path.name}: answers must be named like ja-001.out.json")
        question = _load(path.with_name(path.name.replace(".out.json", ".in.json")))
        answer = _load(path)
        if question.get("format") != FORMAT:
            raise L10nError(f"{path.name}: its .in.json is not an {FORMAT} file")
        if not isinstance(answer.get("translations"), dict):
            raise L10nError(f"{path.name}: no \"translations\" object")
        if answer.get("chunk", question["chunk"]) != question["chunk"]:
            raise L10nError(f"{path.name}: answers chunk {answer['chunk']}, but sits next to {question['chunk']}")
        project.check_locale(question["locale"])
        answers.setdefault(question["locale"], []).append((path.name, question, answer["translations"]))
    if not write:
        return _merge(project, answers, False, partial)
    with project.mutex():  # read, decide and write as one step
        return _merge(project, answers, True, partial)


def _merge(project, answers, write, partial):
    report = {"accepted": [], "held": [], "warnings": [], "missing_glyphs": {}, "written": False}
    source, state, plans = project.load(project.source_locale), project.read_state(), []
    for locale, files in answers.items():
        target = project.load(locale)
        expected, checker, chosen = project.expected(source, target, locale), Checker(project, locale), {}

        def hold(name, item_id, ref, reason, message):
            report["held"].append({"file": name, "id": item_id, "locale": locale, "key": project.label(ref) if ref else "",
                                   "reason": reason, "message": message})

        for name, question, texts in files:
            items = {item["id"]: item for item in question["items"]}
            for item_id in texts:
                if item_id not in items:
                    hold(name, item_id, None, "unknown-id", "this id is not in the chunk")
            for item_id, item in items.items():
                ref, value = Ref(item["table"], item["key"]), texts.get(item_id)
                want = expected.get(ref)
                if want is None:
                    hold(name, item_id, ref, "source-changed", "the source string no longer exists")
                    continue
                if digest(want.identity) != item["source_hash"]:
                    hold(name, item_id, ref, "source-changed", "the source text changed after the chunk was made; make a new chunk")
                    continue
                if not isinstance(value, str) or not value and not project.may_be_empty(ref, want.source):
                    hold(name, item_id, ref, "no-answer", "no translation given")
                    continue
                entries = target[ref.table].entries
                now = digest(entries[ref.key]) if ref.key in entries else None
                if now != item["target_hash"] and entries.get(ref.key) != value:
                    hold(name, item_id, ref, "already-changed", f"someone else wrote '{show(entries.get(ref.key, ''), 40)}' since; kept theirs")
                    continue
                if ref in chosen and chosen[ref][0] != value:
                    hold(name, item_id, ref, "conflict", f"{chosen[ref][1]} gives a different translation; pick one")
                    continue
                findings = checker.check_text(ref, want, value, source[ref.table].notes.get(ref.key)) if value else []
                errors = [f for f in findings if f.severity == "error" and f.check != "glyph"]
                for finding in errors:
                    hold(name, item_id, ref, finding.check, finding.message)
                report["warnings"] += [{"file": name, "id": item_id, "locale": locale, "key": project.label(ref), "reason": f.check,
                                        "message": f.message} for f in findings if f.severity == "warning"]
                if value and checker.fonts:  # the font is at fault, not the translation, so this does not hold it back
                    absent = checker.fonts.missing(T.strip_tags(value, project["tags"]))
                    report["missing_glyphs"].setdefault(locale, [])
                    report["missing_glyphs"][locale] += [c for c in absent if c not in report["missing_glyphs"][locale]]
                if not errors:
                    chosen[ref] = (value, name)
        conflicted = {(h["locale"], h["key"]) for h in report["held"] if h["reason"] == "conflict"}
        for ref in [r for r in chosen if (locale, project.label(r)) in conflicted]:
            del chosen[ref]  # neither side of a conflict wins
        for ref, (value, name) in chosen.items():
            report["accepted"].append({"file": name, "locale": locale, "key": project.label(ref), "text": value})
        plans.append((locale, target, expected, chosen))
    blocking = [h for h in report["held"] if h["reason"] != "already-changed"]
    if not write or not report["accepted"] or (blocking and not partial):
        return report
    for locale, target, expected, chosen in plans:
        for table in project.files:
            changes = {ref.key: value for ref, (value, _) in chosen.items() if ref.table == table}
            if changes and (changes.items() - target[table].entries.items() or target[table].fuzzy & set(changes)):
                project.update(table, locale, changes)
        if project["key_mode"] == "id":
            for ref in chosen:
                project.record(state, locale, ref, expected[ref].identity)
    if project["key_mode"] == "id":
        project.write_state(state)
    report["written"] = True
    return report
