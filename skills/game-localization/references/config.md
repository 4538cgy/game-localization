# Config file

`l10n.config.json` sits in the game project; commit it. All paths are relative to it. Every command looks for it in the current folder and above, or takes `--config PATH`. Unknown settings are an error, so a typo cannot pass silently. Keys starting with `_` are comments.

## Contents
- [Tables](#tables) · [Text inside strings](#text-inside-strings) · [Glossary](#glossary) · [Context](#context) · [Width and fonts](#width-and-fonts) · [Style and voices](#style-and-voices) · [Quieting checks](#quieting-checks) · [Extract rules](#extract-rules) · [State and work files](#state-and-work-files)

## Tables

| Setting | Default | Meaning |
|---|---|---|
| `source_locale` | `"en"` | language the text is written in first |
| `locales` | `[]` | target languages, such as `["ja", "pt-BR", "zh-Hant"]` |
| `key_mode` | `"id"` | `"id"`, or `"source"` when the source text is the key |
| `format` | `"flat-json"` | `flat-json`, `nested-json`, `csv`, `po`, or a path to your own adapter `.py` |
| `files` | `"locales/{locale}.json"` | where tables live. For several tables use an object: `{"ui": "text/{locale}/ui.json", "story": "text/{locale}/story.json"}`. Leave out `{locale}` when one CSV holds all languages |
| `source_file` | none | path of the source table if it does not follow `files`, for example a `.pot` |
| `format_options` | `{}` | options of the format, see [adapters.md](adapters.md) |
| `key_context_separator` | none | source-key mode: with `"::"`, the key `menu::Open` has the text `Open` |
| `plural_suffixes` | `false` | `true` when plurals are keys like `coins_one` and `coins_other` (i18next style). Then each language is asked for the forms it needs |

In source-key mode the source table is generated: `extract --write` adds new keys. `extract --write --prune` also drops keys that are gone from the code. Prune refuses to run if it would drop more than half the table or if some keys are built at run time, because then the list cannot be trusted.

## Text inside strings

| Setting | Default | Meaning |
|---|---|---|
| `placeholders` | `["brace", "printf"]` | `brace` `{0}` `{name:N0}`; `printf` `%s` `%1$d` `%(name)s`; `double-brace` `{{name}}`; `dollar` `${name}`; `icu` `{n, plural, …}` |
| `tags` | `["angle"]` | `angle` for `<b>` and `<color=#f00>` (Unity, HTML); `bbcode` for `[b]` (Godot); `[]` for none |
| `structure_chars` | `[]` | characters your code splits on, such as `["\|"]`; their count must not change |
| `allow_empty` | `[]` | regular expressions, matched against key and source, for strings that may be empty in some languages, such as Korean particles |

Choose only the styles the game really uses. `printf` in a game that never formats with `%` can misread text such as "50%off".

## Glossary

`"glossary": "glossary.csv"`, one row per term and language:

```csv
source,locale,target,accept,avoid,status,note
Ember Oil,ja,残り火の油,,エンバーオイル,approved,fuel for the lamp
Fog Bell|Fog Bells,de,Nebelglocke,Nebelglocken,,draft,ask the art team
Lantern Harbor,*,Lantern Harbor,,,approved,never translated
```

- `source`: several spellings separated by `|`. A term with an upper-case letter matches case-sensitively, so "Might" the stat does not match "you might". Write it in lower case to match any case.
- `locale`: a language, or `*` for all.
- `accept`: other correct forms (plural, inflected), separated by `|`. `avoid`: wordings that are always wrong.
- `status`: `draft` terms only produce warnings.
- Where terms overlap, the longest wins. A single Chinese, Japanese or Korean character counts only when it is the whole string, because it appears inside too many other words.

## Context

`"context": "context.csv"`. Only `key` is required:

```csv
key,where,speaker,max_width,lines,max_chars,tags,note
menu.*,title screen button,,9,,,,
story.orla.*,dialogue box,Orla,22,3,,,
store.tagline,app store short description,,,,80,store,hard limit
```

`*` matches anything. Pattern rows apply first, then the exact row. Columns you add yourself are passed on to translators. Strings tagged `legal`, `store` or `brand` always appear in `review`.

`context_rules` in the config does the same with regular expressions: `[{"key": "^ui\\.tab\\.", "max_width": 6}]`.

Translator comments in PO files and in the CSV `note_column` are added on their own.

## Width and fonts

`max_width` is in em: **box width divided by font size**, both in the same unit. A 180 px button with 24 px text has `max_width` 7.5. Subtract padding first. `lines` is the number of lines that fit.

How to get the numbers: Unity UI, `rectTransform.rect.width / fontSize`; Godot, `size.x / get_theme_font_size("font_size")`; web, `clientWidth / parseFloat(getComputedStyle(el).fontSize)`. If the text shrinks automatically, divide by the smallest size you still find readable.

| Setting | Default | Meaning |
|---|---|---|
| `samples` | `{}` | longest realistic value per placeholder: `{"name": "Wilhelmina", "0": "99999"}` |
| `default_sample` | `"88888"` | used when no sample is given |
| `fonts` | `{}` | per language, `{"ja": {"files": ["Fonts/Body-JP.otf", "Fonts/Fallback.ttf"]}}`. `*` covers the rest |
| `expansion` | `{"ratio": 1.4, "extra": 2.0, "short": 8.0}` | `overflow-risk` fires when a source of at most `short` em grows beyond `ratio` times plus `extra` em. These are starting values to tune |

With TTF, OTF or TTC files, glyph coverage and widths come from the font itself. For a bitmap font or an atlas, list its characters: `{"ja": {"chars": ["Fonts/atlas.txt"]}}`; a text `.fnt` from BMFont works too. `"ignore": "★"` skips characters drawn some other way. Without any font, widths are rough averages and missing glyphs are not checked.

`charset <locale>` prints every character a language uses, for building an atlas; `--missing` prints only those the font lacks. Add digits, punctuation, and everything players can type into names.

## Style and voices

```json
"style": {"*": "Short and warm.", "de": "Informal du.", "ja": "Buttons: noun phrases. System messages: です・ます."},
"voices": {"Orla": {"*": "Old keeper, dry, few words.", "ja": "Plain form."}},
```

These go into every chunk that needs them. A voice applies when the context names that `speaker`.

## Quieting checks

```json
"severity": {"line-break": "off", "edge-space": "info"},
"allow": [{"check": "untranslated", "key": "^menu\\.wiki$", "locale": "de", "reason": "same word in German"}],
"locale_rules": {"de": [{"id": "formal", "pattern": "\\bSie\\b", "message": "we say du", "severity": "error"}]}
```

Use `allow` for a single case and give a reason. Use `severity` only if the check does not fit the project at all. `key` and `source` in `allow` are regular expressions. A `locale_rules` entry with the id of a built-in rule replaces it.

## Extract rules

`extract` is a list, so code, scenes and data can each have a rule.

| Field | Meaning |
|---|---|
| `include`, `exclude` | file patterns. `Editor/**` in `exclude` skips every folder with that name |
| `lexer` | `csharp`, `gdscript`, `javascript`, `python`, `lua`, `c-like`, or an object for another language (below) |
| `calls` | functions whose argument is a key, as regular expressions: `["L\\.T", {"name": "GetLocalizedString", "arg": 1}]`. Arguments count from 0 |
| `ignore_calls` | functions whose text players never see: logging, exceptions, asserts |
| `json_paths` | text inside data files: `["items[].name", "levels.*.title"]` |
| `key_patterns`, `text_patterns` | regular expressions with one group, for scene files and markup. The first finds keys, the second finds hard-coded text |
| `text_pattern`, `ignore_text` | what counts as player-facing text |
| `table` | which table the keys belong to, if there are several |

A comment containing `l10n-ignore` on the same line silences one finding.

Default idea of "player-facing text": if the source language has its own script (Korean, Russian, Japanese…), any literal with such a character. For Latin-script languages, two or more words, or a word ending in `!`, `?` or `…`.

A new language as an object:

```json
"lexer": {"line": ["--"], "block": [["--[[", "]]"]], "quotes": "\"'"}
```

Optional fields: `triple` (multi-line quotes), `template` (JavaScript back-tick), `interpolation` and `verbatim` (prefix letters such as C# `$` and `@`), `chars` (`true` if `'x'` is a character).

Limits: this is a small lexer, not a compiler. A quote inside a JavaScript regular expression can confuse it until the end of the line. Text assembled in a string builder or sent by a server is not seen. In source-key mode, a literal equal to a known key counts as a use of that key, even if the code forgot to call the lookup function.

## State and work files

- `l10n.state.json` (setting `state`) remembers the source text each translation was made from. Commit it: without it, outdated translations cannot be found. On a merge conflict keep both sides' entries. If that fails, delete the file and run `stamp --write`, which accepts everything as current. Source-key mode and PO do not need it.
- `l10n-work/` (setting `work_dir`) holds chunks and answers. Delete a chunk's `.in.json` to release its strings. Delete the folder after `review`, because translator notes are read from it.
- `l10n.state.json.lock` exists for a moment during writes. If a crash leaves it behind, delete it.
