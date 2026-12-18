#!/usr/bin/env python3
"""Extract, check, split, merge and measure game text. Reads only, unless you pass --write.

Exit codes: 0 nothing left to do, 1 something needs work (listed in the output), 2 wrong usage or broken input.
"""
import argparse
import contextlib
import json
import sys
from collections import Counter
from pathlib import Path

if sys.version_info < (3, 10):
    sys.exit("l10n.py needs Python 3.10 or newer; this is %d.%d" % sys.version_info[:2])

sys.dont_write_bytecode = True  # a project's own adapter must not leave cache files in the project
sys.path.insert(0, str(Path(__file__).resolve().parent))
from l10n_core import L10nError, chunks  # noqa: E402
from l10n_core import text as T  # noqa: E402
from l10n_core.checks import LEVELS, SEVERITY, Checker  # noqa: E402
from l10n_core.extract import extract  # noqa: E402
from l10n_core.project import CONFIG_NAME, STARTERS, Project, Ref, find_config, show, _write_text  # noqa: E402
from l10n_core.width import line_width  # noqa: E402

PRESETS = Path(__file__).resolve().parent.parent / "assets" / "presets"


def out(args, data, lines):
    """Print JSON for programs or lines for people."""
    print(json.dumps(data, ensure_ascii=False, indent=1) if args.json else "\n".join(lines))


def capped(args, rows):
    if args.all or len(rows) <= 40:
        return rows
    return rows[:40] + [f"  … {len(rows) - 40} more (use --all or --json)"]


def targets(project, args):
    for locale in args.locale:
        project.check_locale(locale)
    if not project.locales:
        raise L10nError("the config lists no target locales")
    return args.locale or project.locales


def guard(project, args):
    """Take the write lock only when something will be written."""
    return project.mutex() if args.write else contextlib.nullcontext()


# -------------------------------------------------------------------- commands

def cmd_init(args):
    names = sorted(p.stem for p in PRESETS.glob("*.json"))
    if args.preset not in names:
        raise L10nError(f"choose a preset: {', '.join(names)}")
    text, path = (PRESETS / f"{args.preset}.json").read_text(encoding="utf-8"), Path.cwd() / CONFIG_NAME
    if not args.write:
        print(text, end="")
        return 0
    if path.exists():
        raise L10nError(f"{path} already exists")
    path.write_text(text, encoding="utf-8")
    made = [str(path)]
    for kind, header in STARTERS.items():
        extra = Path.cwd() / json.loads(text)[kind]
        if not extra.exists():
            _write_text(extra, header, False, False)
            made.append(str(extra))
    print("wrote " + ", ".join(made) + "\nEdit files, locales and extract rules in the config before anything else.")
    return 0


def cmd_extract(args, project):
    if not project["extract"]:
        raise L10nError("the config has no extract rules; see references/config.md")
    by_source = project["key_mode"] == "source"
    source = project.load(project.source_locale, may_be_absent=by_source)
    have = {(t, k) for t, p in source.items() for k in p.entries}
    found = extract(project, have)
    groups = {t: project._plural_groups(p) for t, p in source.items()}
    bases = {(t, base) for t, g in groups.items() for base, _ in g.values()}
    new = [pair for pair in found.keys if pair not in have and pair not in bases]
    unused = [(t, k) for t, k in have if (t, k) not in found.keys and (t, groups[t].get(k, ("",))[0]) not in found.keys]
    unused.sort()
    written = False
    if args.write and by_source and (new or args.prune and unused):
        if args.prune and any("{locale}" not in template for template in project.files.values()):
            raise L10nError("--prune would delete translations too, because all languages share one file; remove the rows by hand")
        if args.prune and (found.dynamic or len(unused) * 2 > len(have)):
            raise L10nError("--prune refused: some keys are built at run time" if found.dynamic else
                            f"--prune refused: it would drop {len(unused)} of {len(have)} keys. Check the include patterns first")
        separator = project["key_context_separator"]
        with project.mutex():
            for table in project.files:
                current = project.read(table, project.source_locale, may_be_absent=True).entries
                add = {k: k.split(separator, 1)[-1] if separator else k for t, k in new if t == table and k not in current}
                drop = [k for t, k in unused if t == table and args.prune]
                if add or drop:
                    project.update(table, project.source_locale, add, drop)
        written = True
    elif args.write and not by_source:
        raise L10nError('--write only applies to key_mode "source"; with ids, write the text of new keys in the source table yourself')
    data = {
        "files": found.files, "keys": len(found.keys), "written": written,
        "new": [{"table": t, "key": k, "where": found.keys[t, k][:3]} for t, k in new],
        "unused": [{"table": t, "key": k} for t, k in unused],
        "dynamic": [{"where": w, "code": c} for w, c in found.dynamic],
        "hardcoded": [{"where": w, "text": t, "built_at_run_time": d} for w, t, d in found.hardcoded],
    }
    lines = [f"{found.files} files, {len(found.keys)} keys in code, {len(have)} in the source table"]
    title = ("new in code, " + ("added" if written else "add with --write")) if by_source else "used in code but absent from the source table"
    lines += [f"\n{title}: {len(new)}"] + capped(args, [f"  {show(k)}  ({found.keys[t, k][0]})" for t, k in new])
    lines += [f"\nin the source table but not found in code: {len(unused)} (may be built at run time; check before deleting)"]
    lines += capped(args, [f"  {show(k)}" for _, k in unused])
    lines += [f"\nkeys built at run time, cannot be extracted: {len(found.dynamic)}"]
    lines += capped(args, [f"  {w}  {c}" for w, c in found.dynamic])
    lines += [f"\nhard-coded text that never reaches the translator: {len(found.hardcoded)}"]
    lines += capped(args, [f"  {w}  {show(t)}{'  [built at run time]' if d else ''}" for w, t, d in found.hardcoded])
    out(args, data, lines)
    broken = bool(found.dynamic or found.hardcoded or (new and not written))
    return 1 if broken else 0


def cmd_status(args, project):
    source, state, rows = project.load(project.source_locale), project.read_state(), []
    for locale in targets(project, args):
        target = project.load(locale)
        expected, todo = chunks.pending(project, locale, source, target, state, chunks.WANT[:3])
        why = Counter(todo.values())
        extra = sum(1 for t, p in target.items() for k, v in p.entries.items()
                    if v and Ref(t, k) not in expected and not project.optional_plural(Ref(t, k), expected))
        unknown = sum(1 for r in expected if target[r.table].entries.get(r.key) and project.seen(state, locale, r) is None)
        handed = sum(1 for r in chunks.claimed(project, locale, expected) if r in todo)
        rows.append({"locale": locale, "strings": len(expected), "missing": why["missing"], "stale": why["stale"],
                     "untranslated": why["untranslated"], "extra": extra, "in_chunks": handed,
                     "no_baseline": unknown if project["key_mode"] == "id" else 0})
    lines = [f"{'locale':<10}{'strings':>8}{'missing':>9}{'stale':>7}{'untranslated':>14}{'extra':>7}{'in_chunks':>11}"]
    for r in rows:
        lines.append(f"{r['locale']:<10}{r['strings']:>8}{r['missing']:>9}{r['stale']:>7}{r['untranslated']:>14}{r['extra']:>7}{r['in_chunks']:>11}")
        if r["no_baseline"]:
            lines.append(f"  {r['no_baseline']} translation(s) have no recorded source, so edits to their source go unnoticed; run: stamp {r['locale']} --write")
    out(args, rows, lines)
    return 1 if any(r["missing"] or r["stale"] for r in rows) else 0


def cmd_check(args, project):
    source, state, findings = project.load(project.source_locale), project.read_state(), []
    locales = targets(project, args)
    for locale in locales:
        findings += Checker(project, locale).run(source, project.load(locale), state)
    floor = LEVELS.index(args.level)
    shown = [f for f in findings if LEVELS.index(f.severity) >= floor and (not args.only or f.check in args.only)]
    count = Counter(f.severity for f in shown)
    notes = []
    for locale in locales:
        if T.language(locale) in T.RTL:
            notes.append(f"{locale}: right-to-left. Letter joining, mixed-direction order and mirrored layout are not checked here; look at real screens")
        if project.fonts(locale) is None:
            notes.append(f"{locale}: no font configured, so missing glyphs are not checked and widths are rough")
    lines = []
    for locale in locales:
        mine = [f for f in shown if f.locale == locale]
        if mine:
            lines.append(f"{locale}:")
            rows = []
            for f in sorted(mine, key=urgency):
                rows.append(f"  {f.severity:<8}{f.check:<19}{project.label(Ref(f.table, f.key))}: {f.message}")
            lines += capped(args, rows)
    lines += [f"note: {n}" for n in notes]
    lines.append(f"{count['error']} error(s), {count['warning']} warning(s), {count['info']} info")
    out(args, {"findings": [f.as_dict() for f in shown], "notes": notes, "count": {k: count[k] for k in LEVELS}}, lines)
    fail = LEVELS.index(args.fail_on)
    return 1 if any(LEVELS.index(f.severity) >= fail for f in shown) else 0


def urgency(finding):
    """Errors first; among growth warnings, the largest growth first."""
    growth = float(finding.message.split("x", 1)[0]) if finding.check == "overflow-risk" else 0
    return -LEVELS.index(finding.severity), -growth


def cmd_chunk(args, project):
    known = {(t, k) for t, p in project.load(project.source_locale).items() for k in p.entries}
    where = extract(project, known).keys if project["extract"] else {}
    include = args.include or ["missing", "stale"]
    with guard(project, args):  # two planners must not hand out the same string
        report = chunks.make(project, args.locale, include, args.max_chars, args.max_items, where, args.write)
    lines = [f"{report['locale']}: {report['pending']} string(s) need work, {report['already_handed_out']} already in open chunks"]
    lines += [f"  {c['file']}  {c['items']} string(s)" for c in report["chunks"]]
    if report["chunks"]:
        lines.append("wrote the files above; give each one to exactly one translator" if args.write else "nothing written; add --write")
    out(args, report, lines)
    return 0


def cmd_merge(args, project):
    paths = [Path(p) for p in args.files]
    report = chunks.merge(project, paths, args.write, args.partial)
    lines = [f"{len(report['accepted'])} accepted, {len(report['held'])} held back, {len(report['warnings'])} warning(s)"]
    for title, rows in (("held back", report["held"]), ("warnings", report["warnings"])):
        if rows:
            lines.append(f"{title}:")
            lines += capped(args, [f"  {r['file']} #{r['id']} {r['key']}: {r['reason']}: {r['message']}" for r in rows])
    for locale, absent in report["missing_glyphs"].items():
        if absent:
            lines.append(f"the {locale} font lacks {''.join(absent)}  Keep the wording and extend the font; check reports it until then")
    if report["written"]:
        lines.append("written")
    elif args.write and report["accepted"]:
        lines.append("nothing written; fix the answers above, or add --partial to store the accepted ones now")
    elif report["accepted"]:
        lines.append("dry run, nothing written; add --write")
    out(args, report, lines)
    return 1 if report["held"] else 0


def cmd_stamp(args, project):
    """Record the current source text as the one each translation was made from."""
    total, forced = 0, set(args.key)
    with guard(project, args):
        source, state = project.load(project.source_locale), project.read_state()
        for locale in targets(project, args):
            target = project.load(locale)
            for ref, want in project.expected(source, target, locale).items():
                if not target[ref.table].entries.get(ref.key):
                    continue
                if ref.key in forced or want.base in forced or not forced and (args.force or project.seen(state, locale, ref) is None):
                    project.record(state, locale, ref, want.identity)
                    total += 1
        if args.write and total:
            project.write_state(state)
    out(args, {"stamped": total, "written": args.write}, [f"{total} translation(s) " + ("recorded" if args.write else "would be recorded; add --write")])
    return 0


def cmd_prune(args, project):
    """Delete translations whose source string is gone."""
    source, report, shared = project.load(project.source_locale), {}, [t for t, p in project.files.items() if "{locale}" not in p]
    if shared:
        raise L10nError("all languages share one file, so deleting a key removes every language; edit that file by hand")
    with guard(project, args):
        for locale in targets(project, args):
            target = project.load(locale)
            expected = project.expected(source, target, locale)
            report[locale] = []
            for table, parsed in target.items():
                gone = [k for k in parsed.entries if Ref(table, k) not in expected and k not in source[table].entries
                        and not project.optional_plural(Ref(table, k), expected)]
                report[locale] += gone
                if gone and args.write:
                    project.update(table, locale, {}, gone)
    lines = []
    for locale, gone in report.items():
        lines.append(f"{locale}: {len(gone)} {'deleted' if args.write else 'would be deleted; add --write'}")
        lines += capped(args, [f"  {show(k)}" for k in gone])
    out(args, report, lines)
    return 0


def cmd_charset(args, project):
    """Every character a locale uses, for building a font atlas."""
    fonts = project.fonts(args.locale)
    if args.missing and fonts is None:
        raise L10nError(f"no font configured for {args.locale}")
    chars = set()
    for parsed in project.load(args.locale).values():
        for value in parsed.entries.values():
            chars |= {c for c in T.strip_tags(value, project["tags"]) if ord(c) > 32}
    if args.missing:
        chars = set(fonts.missing("".join(chars)))
    text = "".join(sorted(chars))
    out(args, {"locale": args.locale, "count": len(chars), "characters": text}, [text])
    return 0


ACCENTS = str.maketrans("aceinosuyzACEINOSUYZ", "åçéîñöšûýžÅÇÉÎÑÖŠÛÝŽ")


def cmd_pseudo(args, project):
    """Fake translation that shows hard-coded text, cut-off text and broken joins before real work starts."""
    source, locale, total = project.load(project.source_locale), project["pseudo_locale"], 0
    checker = Checker(project, locale)

    def fake(text):
        keep = [(t.start, t.end) for t in T.placeholders(text, checker.flat_styles)[0]]
        keep += [m.span() for p, s in ((T.ANGLE, "angle"), (T.BBCODE, "bbcode")) if s in project["tags"] for m in p.finditer(text)]
        body, at = "", 0
        for start, end in sorted(keep):
            body += text[at:start].translate(ACCENTS) + text[start:end]
            at = max(at, end)
        body += text[at:].translate(ACCENTS)
        grow = round(line_width(checker.sample(text)) * args.grow / 100 / 0.54)
        return f"⟦{body}{'~' * grow}⟧"

    if checker.icu:
        raise L10nError("pseudo text is not supported for ICU messages; use the pseudo locale of your i18n library")
    if project["key_mode"] == "source" and project["format"] == "po":
        raise L10nError("make PO pseudo text with: msgfilter or a translation tool")
    with guard(project, args):
        for table, parsed in source.items():
            changes = {k: fake(v) for k, v in parsed.entries.items() if v}
            total += len(changes)
            if args.write:
                project.update(table, locale, changes)
    out(args, {"locale": locale, "strings": total, "written": args.write},
        [f"{total} string(s) " + (f"written for '{locale}'; run the game in it" if args.write else "ready; add --write")])
    return 0


REASONS = {
    "overflow": "does not fit", "overflow-near": "barely fits", "overflow-risk": "much longer than the source",
    "stale": "source changed", "untranslated": "same as the source", "leftover-words": "source words left",
    "inconsistent": "translated in several ways", "same-target": "looks like another string", "locale-rule": "language rule",
    "glossary": "glossary", "glossary-avoid": "glossary", "placeholder": "placeholder", "placeholder-format": "number format",
}


def cmd_review(args, project):
    """A short Markdown list of what a person who reads the language should look at."""
    project.check_locale(args.locale)
    source, target, state = project.load(project.source_locale), project.load(args.locale), project.read_state()
    expected, rows = project.expected(source, target, args.locale), {}

    def note(ref, why):
        if target[ref.table].entries.get(ref.key):
            rows.setdefault(ref, []).append(why)

    risky, marked = [], set(args.tag or ["legal", "store", "brand"])
    for ref in expected:
        hit = marked & {t.strip() for t in str(project.context(ref).get("tags", "")).split(",")}
        if hit:
            note(ref, "always reviewed: " + ", ".join(sorted(hit)))
    folder = project.root / project["work_dir"]
    for path in sorted(folder.glob(f"{args.locale}-*.out.json")):
        question = path.with_name(path.name.replace(".out.json", ".in.json"))
        if question.is_file():
            items = {i["id"]: i for i in chunks._load(question)["items"]}
            for item_id, text in (chunks._load(path).get("notes") or {}).items():
                if item_id in items and text:
                    note(Ref(items[item_id]["table"], items[item_id]["key"]), "translator: " + text)
    for f in Checker(project, args.locale).run(source, target, state):
        if f.check == "overflow-risk":
            risky.append(f)
        else:
            note(Ref(f.table, f.key), f"{REASONS.get(f.check, f.check)}: {f.message}")
    for f in sorted(risky, key=urgency)[:50]:  # a longer list would not be read; check --only overflow-risk has them all
        note(Ref(f.table, f.key), f"{REASONS[f.check]}: {f.message}")
    drafts = [t for t in project.glossary if t["draft"] and t["locale"] in T.locale_chain(args.locale)]
    cell = lambda s: s.replace("|", "\\|").replace("\n", "⏎")
    lines = [f"# {args.locale}: strings to review", "", f"{len(rows)} of {len(expected)} strings. The rest passed every automatic check; "
             "that says nothing about style, so also read a few whole scenes in the game.", ""]
    if drafts:
        lines += ["## Glossary terms waiting for a decision", ""] + [f"- {t['sources'][0]} → {t['target']}" + (f" ({t['note']})" if t["note"] else "") for t in drafts] + [""]
    lines += ["| Key | Source | Translation | Why |", "|---|---|---|---|"]
    for ref, why in rows.items():
        want = expected.get(ref)
        lines.append(f"| {cell(project.label(ref))} | {cell(want.source if want else '')} | {cell(target[ref.table].entries[ref.key])} | {cell('; '.join(why))} |")
    if args.out:
        _write_text(Path(args.out).resolve(), "\n".join(lines) + "\n", False, False)
        print(f"wrote {args.out}: {len(rows)} string(s)")
    else:
        data = [{"table": r.table, "key": r.key, "why": w, "target": target[r.table].entries[r.key]} for r, w in rows.items()]
        out(args, data, lines)
    return 0


# ---------------------------------------------------------------- command line

def build():
    shared = argparse.ArgumentParser(add_help=False)
    shared.add_argument("--config", help=f"path to {CONFIG_NAME} (default: search upwards from here)")
    shared.add_argument("--json", action="store_true", help="print JSON")
    shared.add_argument("--all", action="store_true", help="print every row instead of the first 40")
    parser = argparse.ArgumentParser(prog="l10n.py", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True, metavar="COMMAND")

    def add(name, run, text, write=None):
        p = sub.add_parser(name, parents=[shared], help=text, description=text)
        p.set_defaults(run=run)
        if write:
            p.add_argument("--write", action="store_true", help=write)
        return p

    p = add("init", cmd_init, "print a starting config for your engine",
            f"create {CONFIG_NAME} and empty glossary and context files in this folder")
    p.add_argument("--preset", default="", help="unity-csharp, godot or web")
    p = add("extract", cmd_extract, "compare code with the source table; list hard-coded text",
            "add new keys to the source table (source-text keys only)")
    p.add_argument("--prune", action="store_true", help="with --write: also drop keys no longer found in code")
    p = add("status", cmd_status, "count missing, stale and extra strings per language")
    p.add_argument("locale", nargs="*")
    p = add("check", cmd_check, "run every check on the translations")
    p.add_argument("locale", nargs="*")
    p.add_argument("--only", action="append", choices=sorted(SEVERITY), metavar="CHECK", help="show only this check (repeatable)")
    p.add_argument("--level", choices=LEVELS, default="info", help="hide findings below this level")
    p.add_argument("--fail-on", choices=LEVELS, default="error", help="exit 1 from this level up (default: error)")
    p = add("chunk", cmd_chunk, "split strings that need work into files for translators", "create the chunk files")
    p.add_argument("locale")
    p.add_argument("--include", action="append", choices=chunks.WANT, help="default: missing and stale. flagged: translated, but check has an error or warning")
    p.add_argument("--max-chars", type=int, default=4000, help="source characters per chunk (default 4000)")
    p.add_argument("--max-items", type=int, default=80, help="strings per chunk (default 80)")
    p = add("merge", cmd_merge, "check finished .out.json files and store them", "store the answers")
    p.add_argument("files", nargs="+")
    p.add_argument("--partial", action="store_true", help="with --write: store accepted answers even if others are held back")
    p = add("stamp", cmd_stamp, "record which source text translations belong to", "save the record")
    p.add_argument("locale", nargs="*")
    p.add_argument("--key", action="append", default=[], help="accept this key as up to date (repeatable)")
    p.add_argument("--force", action="store_true", help="accept every translation as up to date")
    p = add("prune", cmd_prune, "delete translations whose source string is gone", "delete them")
    p.add_argument("locale", nargs="*")
    p = add("review", cmd_review, "list what a person should read, as Markdown")
    p.add_argument("locale")
    p.add_argument("--tag", action="append", help="context tags that always need a person (default: legal, store, brand)")
    p.add_argument("--out", help="write the list to this file")
    p = add("charset", cmd_charset, "print every character a language uses, for a font atlas")
    p.add_argument("locale")
    p.add_argument("--missing", action="store_true", help="only those the configured font cannot draw")
    p = add("pseudo", cmd_pseudo, "make a fake longer language to find hard-coded and cut-off text", "store it under pseudo_locale")
    p.add_argument("--grow", type=int, default=35, help="extra width in percent (default 35)")
    return parser


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    args = build().parse_args(argv)
    try:
        if args.command == "init":
            return args.run(args)
        project = Project(args.config or find_config(Path.cwd()))
        return args.run(args, project)
    except L10nError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
