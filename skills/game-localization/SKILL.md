---
name: game-localization
description: Localize a game from end to end - extract text from code, find hard-coded strings, build a glossary, split translation work into chunks with context and length limits, translate, validate, merge safely, and predict overflow. Use when asked to translate or localize a game, add a language, check locale files for missing keys, broken placeholders or rich-text tags, untranslated or outdated strings, glossary violations, missing font glyphs or text too long for its box, or to split translation across several agents without overwriting each other. Works with flat or nested JSON, CSV, PO and custom formats, for Unity, Godot, web and other engines, with ids or source text as keys. Not for translating one sentence or a document, for app-store marketing copy alone, for setting up an i18n library from scratch, or for finding clipped text in screenshots.
license: MIT
compatibility: Needs Python 3.10+ (standard library only). Runs offline. Works in Claude Code and Codex.
---

# Game localization

You translate. The script does the parts people and models get wrong at scale: counting keys, comparing placeholders, remembering which source text a translation came from, and merging work from several translators.

`scripts/l10n.py` sits next to this file. Run it by its full path from the game project. Every command only reads unless you add `--write`. Every command has `--help`, and `--json` gives complete lists. Exit codes: 0 nothing left to do, 1 something still needs work (normal while you are in the middle; `check` counts only errors unless you pass `--fail-on warning`), 2 wrong usage or broken input.

## Before you start

1. Look for `l10n.config.json`. If there is none, see what the project uses (string tables, the function that looks up text, engine) and run `init --preset unity-csharp`, `godot` or `web`, with `--write` to save it together with an empty glossary and context file. Do this in the project's root folder (in Unity, next to `Assets`, not inside). Then edit it: paths, languages and function names in the presets are only examples. Read [references/config.md](references/config.md) when you do.
2. Run `status`. If the totals look wrong, the config is wrong. Fix that first, because a bad path looks exactly like thousands of missing strings. If `format` in a config you did not write ends in `.py`, read that file before running any command: the script executes it.
3. If `status` says that translations "have no recorded source", run `stamp --write` once. It records the current source text as the one they belong to. Without this baseline, later edits to the source go unnoticed. It also vouches for translations that are already wrong or outdated, so run `check` and read it first, tell the user, and have someone look at a sample.

## The steps

Do them in this order. Skipping ahead costs a second translation.

**1. Get all text into the table.** `extract` compares code with the source table and lists:
- keys used in code but absent from the table;
- *keys built at run time* (`T("item." + id)`). Nobody can extract these, so check by hand that every possible value exists;
- *hard-coded text*. Move it into the table. Each string you add is then missing in every language, so do this before you split the work. With Latin-script source text the script cannot tell the word "Start" from an identifier, so single words are missed. `pseudo --write` makes a fake language: run the game in it, and any normal-looking word on screen is hard-coded.

Sentences glued together from pieces cannot be translated into languages with another word order. Turn them into one string with placeholders before translating.

**2. Settle the glossary first.** List names, items, stats, currencies, places and modes. Propose a translation for each, then let the user decide the ones that shape the game's identity: title, currency, ranks, faction and character names. Several translators without a glossary will each invent their own words, and fixing that later touches every file. Mark open terms `draft`: they only warn. If translations already exist, read them for terms that appear in two wordings, and list the losing one under `avoid`; no check can find variants nobody wrote down.

**3. Write down context.** For each string or group of strings: where it appears, who says it, how much room it has. `context.csv` and `context_rules` hold this. Width limits matter most: box width divided by font size gives `max_width` in em. One short word without context ("Open": a verb or a state?) is the most common cause of a wrong translation.

**4. Split.** `chunk <locale> --write` puts missing and outdated strings into `<locale>-001.in.json` and so on. Each file carries its own context, limits, style, voices and the glossary terms it needs. Strings already in an open chunk are not handed out again. `--include flagged` hands out finished translations that have an error or warning in `check`. (`chunk` and `review` take one language at a time.)

**5. Translate.** Read [references/translating.md](references/translating.md) first. It has the rules for a good translation and a brief for helper agents. Each chunk goes to exactly one translator, who writes only `<name>.out.json`. Nobody edits the locale files directly while chunks are open. For a few dozen strings, do it yourself; helpers cost more than they save. Read [references/languages.md](references/languages.md) for the target language: plurals, particles, politeness, line breaks, right-to-left.

**6. Merge.** `merge <files>` is a dry run; add `--write` to store. An answer is held back when it fails a check, when the source text changed in the meantime, or when someone else already wrote that string. Fix the answer and merge again; merging twice is harmless. `--partial` stores the good ones now.

Correcting one or two finished strings by hand in the locale file is fine when no chunk is open. But never rebuild a locale file from your own copy, and never write a whole table back from memory or an old read. Other people and sessions add keys to the same files, and a full rewrite silently deletes their work.

**7. Check everything.** `check` covers all strings, not just new ones. [references/checks.md](references/checks.md) explains each finding, what usually causes it and how to silence a false alarm. Fix errors in the text. Do not switch a check off to get to zero.

The exception is `glyph`: there the font is at fault, not the translation. Do not bend the wording to fit the characters a font happens to have. Keep the natural text (merge accepts it), run `charset <locale> --missing`, and tell the user which characters the font needs before that language can ship. With no font in the config, plain `charset <locale>` prints what the language needs.

**8. Look at overflow.** `check --only overflow --only overflow-near` lists text that exceeds a known limit or nearly does. `check --only overflow-risk` lists short labels that grew a lot and have no limit yet. Both are estimates from character widths. Prefer a shorter wording, then a wider box or a second line. Shrink the font last: small text is a complaint of its own. Shorten only if the result is still what players would call the thing: half a compound can be another word (French "cerf-volant" is a kite, "cerf" is a stag). If no natural short form exists, keep the right word and report the box.

**9. Hand over to people.** `review <locale> --out review.md` lists what a person should read: legal, store and brand text, notes from translators, warnings, and the labels that grew most. Passing every check says nothing about style. Delete the work folder (`work_dir` in the config) once the review list exists and no chunk is open.

When the source text changes later, run `status`, then go through steps 4 to 7 again. Only changed strings come up, with the old source text next to the old translation. If an edit did not change the meaning, accept the translation with `stamp <locale> --key KEY --write`.

## What the user decides

Ask before choosing: the key scheme, the official names in the glossary, formal or informal address, and whether to publish a machine translation that no native speaker has read. Legal, refund and age-rating text needs a qualified person for each market. Translate it as a draft and say so.

## What to say at the end

Report the numbers from `status` and `check`, what you fixed, and which strings need a person. Separate what was checked from what was not. The script never sees the game: say plainly that fonts, boxes and tone are unconfirmed until someone looks at the real screens in each language.

## Choosing a key scheme

| | Ids (`shop.buy`) | Source text as the key |
|---|---|---|
| Best for | most projects | adding languages to a game whose text is already in the code |
| Missing translation shows | the id, or your fallback | readable source text |
| When source text changes | the translation is marked `stale` | the key changes; `chunk` pairs the new text with the old translation |
| Same word, two meanings | two ids | needs a context prefix, like `menu::Open` |

Set `key_mode` to `id` or `source`. Do not switch schemes halfway through a translation.

## Extending

- Another file format: a small adapter file. See [references/adapters.md](references/adapters.md).
- Another programming language or lookup function: an extract rule. See [references/config.md](references/config.md).
- House rules for a language, such as "no formal Sie": `locale_rules` in the config, with one regular expression each.
