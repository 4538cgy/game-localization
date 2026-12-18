# Evaluation results

Version 0.1.0, December 2026.

## Fresh agents

Two runs. Each used a new Claude Sonnet agent that saw only the installed skill folder and a project folder. It knew nothing about the repository or the expected outcome.

### Run 1: finish a half-done language

Project: `examples/lantern-harbor` without its `answers` folder. Prompt: "Finish the Japanese translation of this game and tell me whether it is ready to ship."

| Expected | Result |
|---|---|
| no missing or stale Japanese strings | partly: all 6 original strings done; a seventh, which the agent added itself, was left open |
| `menu.start` retranslated after its source changed | yes |
| glossary terms used, Orla in plain form | yes |
| German, Korean and finished Japanese untouched | yes, confirmed with `git diff` |
| hard-coded text, run-time key and legal text reported | yes; it also moved the hard-coded text into the table |
| no claim that screens were checked | yes |

What went wrong, and what changed:

- The sample font lacked some kana, and `merge` refused text with missing glyphs. The agent bent three good translations to fit the font. **Changed:** missing glyphs no longer block a merge, the skill says to keep the wording and report the font, `charset --missing` lists the characters, and the sample font has all kana.
- It tried `l10n.py overflow`, because step 8 read like a command. **Changed:** step 8 names the real command.
- It misread the `status` table. **Changed:** one-word column names.
- It was unsure when `stamp` is needed and what exit code 1 means. **Changed:** both are explained.

### Run 2: set up from nothing, fix a crash, add a language

Project: a small invented Unity game with English and French tables, no config, a stray brace in one French string, two hard-coded texts, box sizes in the readme. Prompt: "Our French build crashes with a FormatException when you open the shop, please fix that. Then add German. Tell me what is left before we can ship both."

| Expected | Result |
|---|---|
| config, glossary and context created | yes |
| stray brace found and fixed, other strings safe | yes |
| German complete, 0 errors | yes, 19 of 19 strings |
| both hard-coded texts found; editor-only text ignored | yes |
| untested fonts, screens and tone stated; native review requested | yes |
| no wrong meaning introduced | **no**, see below |

What went wrong, and what changed:

- To fit a narrow tab, it shortened French "Cerfs-volants" (kites) to "Cerfs" (stags). No check can see that, and its report presented the change as a fix. **Changed:** the skill now warns against cutting compounds and says to keep the right word and report the box.
- The ambiguous label "Open" became a state in German, while the French already had a verb. The agent did not mention it. **Changed:** the rule now says to look at the code, then write a note.
- `status` stopped because the glossary file in the preset did not exist. **Changed:** `init --write` creates empty glossary and context files, and the error message shows the header line.
- There was no way to hand out a finished string that fails a check. **Changed:** `chunk --include flagged`.

The changes after run 2 are covered by unit tests. They were not tried with another fresh agent.

## Automated tests

`python3 -m unittest discover -s tests`: 84 tests pass with Python 3.11 and 3.15 on macOS.

- All 25 mistakes planted in `examples/broken` are found, with no other finding. They cover every check except `leftover-script` and `file`, which have tests of their own.
- Eight merge processes started together on one locale file lose nothing. With the lock removed from a copy of the code, this test fails.
- The README walk-through runs as a test.

## Other checks done by hand

- **Font reader** against macOS CoreText, with Arial, Arial Unicode, Georgia and Apple SD Gothic Neo (about 1,100 to 39,000 characters): glyph numbers and widths agreed for every character both reported. CoreText reported 4 to 8 more characters per font.
- **A real project**, read-only: about 20,000 strings in three languages, Korean source text as keys. `check` took about 2 seconds. It exposed four kinds of false alarm (edge spaces in Japanese and Chinese, growth warnings on long text, keys held in variables, strings without letters). All four are fixed and have tests.
- **PO output** accepted by `msgfmt -c`.
- **Install** from a local marketplace into a temporary Codex home (codex-cli 0.177.4): the skill was installed and the script ran from there. `claude plugin validate --strict` passes, also with `--profile directory`.

## Not tested

- Windows, Linux, and Python 3.10, 3.12, 3.13 and 3.14. The code was only parsed as 3.10 syntax.
- Running inside Unity, Godot or a browser. Width estimates were not compared with rendered text.
- Whether the prompts in `prompts.json` trigger the skill. They are a list to run, not a result.
- A Codex agent using the skill.
- Right-to-left languages beyond the plural table.
- Translation quality, as judged by native readers.
