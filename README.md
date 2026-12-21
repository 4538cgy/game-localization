# Game Localization

A skill for Claude Code and Codex that takes a game from "all text is in one language" to checked translations: extract, translate, merge, and find text that will not fit.

Your agent does the translating. One offline script does the bookkeeping:

- **Extract**: finds keys in code and scenes, keys built at run time, and hard-coded text that never reaches a translator.
- **Split**: hands out work in small files that carry context, speaker voice, glossary terms and length limits.
- **Check**: 25 checks for missing and outdated strings, placeholders, rich-text tags, plural forms, glossary terms, leftover source text, missing font glyphs and overflow.
- **Merge**: several translators can work at once. An answer is stored only if nobody changed that string in the meantime.
- **Review**: a short list of what a person who reads the language should look at.

It works with ids (`shop.buy`) or source text as keys, and reads flat JSON, nested JSON, CSV and PO. Other formats need a small adapter. There are presets for Unity, Godot and web games.

It needs Python 3.10 or newer and nothing else. It never uses the network, and it changes files only with `--write`.

## Install

Claude Code:

```
/plugin marketplace add 4538cgy/game-localization
/plugin install game-localization@game-localization
```

Any agent that reads Agent Skills (Claude Code, Codex, Cursor, Gemini CLI, GitHub Copilot and others):

```
npx skills add 4538cgy/game-localization
```

Gemini CLI:

```
gemini extensions install https://github.com/4538cgy/game-localization
```

Codex: add this repository as a plugin marketplace, then install `game-localization`. You can also copy `skills/game-localization` into your skills folder.

Then ask, for example:

- "Add Japanese to this game. Set up the glossary first."
- "Which translations are out of date since I edited the English text?"
- "Check our German for text that will not fit."

## Try it on the sample

`examples/lantern-harbor` is a made-up lighthouse game in English, German, Korean and unfinished Japanese. Run this from the root of this repository. It works on a copy:

```bash
cp -r examples/lantern-harbor /tmp/lantern-harbor
L10N="$PWD/skills/game-localization/scripts/l10n.py"
cd /tmp/lantern-harbor
python3 "$L10N" status
python3 "$L10N" extract
```

`status` shows 5 missing and 1 stale string in Japanese. `extract` finds one hard-coded text and one key built at run time. Now hand out the work and merge a prepared answer:

```bash
python3 "$L10N" chunk ja --write
cp answers/ja-001.out.json l10n-work/
python3 "$L10N" merge l10n-work/ja-001.out.json --write
```

Nothing is written: the answer turned `{cost}` into `{コスト}`. Repair it and merge again:

```bash
python3 -c "import pathlib; p = pathlib.Path('l10n-work/ja-001.out.json'); p.write_text(p.read_text('utf-8').replace('{コスト}', '{cost}'), 'utf-8')"
python3 "$L10N" merge l10n-work/ja-001.out.json --write
python3 "$L10N" check
python3 "$L10N" review ja
```

Six strings are stored, `check` reports no errors, and `review` lists the store line, the legal line and one note from the translator.

More samples:

| Folder | Shows |
|---|---|
| `examples/broken` | 25 deliberate mistakes. The tests require that each is found and nothing else is |
| `examples/formats/nested-json` | nested JSON with ICU plurals |
| `examples/formats/csv-godot` | one CSV for all languages, BBCode, scene files |
| `examples/formats/po` | gettext with contexts, plurals and a fuzzy entry |
| `examples/formats/source-key` | Korean source text as the key |
| `examples/formats/custom-adapter` | a home-made `.lang` format in 35 lines |

## Make it yours

Start with `l10n.py init --preset unity-csharp` (or `godot`, `web`), then edit `l10n.config.json`:

- table paths, languages, placeholder and tag styles;
- which functions look up text, for extraction;
- glossary and context as CSV files, style and character voices;
- fonts, for real character widths and missing glyphs;
- your own rules per language, and which checks matter.

Details: [config](skills/game-localization/references/config.md), [checks](skills/game-localization/references/checks.md), [adapters](skills/game-localization/references/adapters.md).

## Limits

- Widths are estimates. With your font file they use its real character widths, but not kerning, outlines or auto-shrink. Without one they are averages. Only the real screen proves that text fits.
- Automatic checks do not judge meaning or style. Have a native reader look at the result.
- For right-to-left languages it checks the text, not letter shaping, direction or mirrored layout. Wrapping is not estimated well for Thai and other languages without spaces.
- The extractor is a small lexer, not a compiler. One-word English literals look like identifiers; the `pseudo` command helps you see them in the game.
- It does not read Unity's binary string-table assets. Export them to CSV first. Plural rows in Godot CSV files are kept but not checked.

Run on macOS with Python 3.11 and 3.15. Windows and Linux are untested. No engine was started: the Unity and Godot parts were tested on text files only.

If all your text is in gettext PO, also look at gettext's own `msgfmt -c` and [Translate Toolkit's pofilter](https://docs.translatehouse.org/projects/translate-toolkit/en/latest/commands/pofilter.html), which have more PO-specific checks. This plugin adds the parts around them: extraction rules for game code, work files with context, safe merging, font coverage and width.

## Tests

```bash
python3 -m unittest discover -s tests
```

[MIT licence](LICENSE). Data sources are listed in [NOTICE.md](NOTICE.md).
