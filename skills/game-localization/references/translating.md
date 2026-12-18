# Translating chunks

## The answer file

For `l10n-work/ja-001.in.json` write `l10n-work/ja-001.out.json`:

```json
{
  "chunk": "ja-001",
  "translations": {"1": "灯をともす", "2": "{cost} コインを返しました。"},
  "notes": {"2": "Source may mean store credit, not coins. Please check."}
}
```

Answer by `id`, never by key, and check that each note carries the id of its own string. Keys can be whole sentences, and one changed character would lose the answer. Answer every id. If a string cannot be translated with the information given, translate your best reading and write a note; do not skip it.

## What the fields mean

`why` is `missing`, `stale`, `untranslated` or `flagged` with the problem to fix. For `stale`, `old_source` and `current` show what changed: keep what still fits. `used_in` points to the code; open it when a short string is ambiguous. `plural` names the form with example numbers. `same_text_elsewhere` is how the same source was translated before: reuse it unless the place calls for something else.

## Rules for good game text

1. Translate what the string does in its place, not its words. "Open" on a button is an action. "Open" on a shop sign is a state. If the context does not tell you which, look at the code, and if that does not help either, write a note.
2. Keep placeholders, tags and line-break marks exactly. Move them where the grammar wants them.
3. Use glossary terms as given. If one does not fit a sentence, write a note. Do not invent a variant.
4. Stay inside `max_width` and `max_chars` on the first try. Buttons and tabs: the shortest natural word. Drop articles and "please" before you drop meaning. Never cut a compound or a name in half to fit: the rest may mean something else. If nothing natural fits, give the best full wording and say so in a note.
5. Error and system messages use the plain words players know from other games. Keep setting and flavour for names and dialogue. A themed error message leaves players unsure what went wrong.
6. Each speaker keeps one voice. Decide politeness from who talks to whom.
7. Do not add, explain or soften. Do not leave a word in the source language because it sounds good.
8. If the font lacks a character, keep the right word. The font gets extended; `merge` lists what it needs.
9. Numbers, dates, currency and units: if the code formats them, leave them alone. "10,000" versus "1万", or month names, is work for the formatter, not for the translation.

## Sharing the work between agents

Worth it from a few hundred strings. Below that, one translator is faster and more consistent.

- One chunk, one agent, one output file. Agents never touch locale files, the glossary or the state file.
- Keep a speaker's lines with one agent where you can. `chunk` keeps the table's order, so scenes stay together if the table is ordered by scene. Larger chunks (`--max-chars`) keep more together; very large ones get sloppy near the end.
- Only the lead runs `merge --write`. Two merges at the same moment are still safe, because writes take turns and each one reads the file again first.
- Collect new terms from the notes after the first round. Settle them in the glossary, run `check` again, and fix the strings that now fail.

Brief for a helper agent. Fill in the brackets:

> Translate one file of game text from [source language] into [target language]. The game: [one sentence about genre, setting and mood].
> Read `[path]/ja-001.in.json`. It contains the style, the voices, the glossary, the limits and every string with its context. Read "Rules for good game text" in `[skill path]/references/translating.md` and the section on [target language] in `references/languages.md`.
> Write only `[path]/ja-001.out.json`, in the form described under `how_to_answer`. Answer every id. Copy placeholders and tags exactly. Put doubts in `notes`, one sentence each.
> Then run `python3 [skill path]/scripts/l10n.py merge [path]/ja-001.out.json --config [path to l10n.config.json]` without `--write`. Fix what it holds back and repeat until nothing is held back.
> Do not edit any other file. Report how many strings you translated and which notes matter most.

A smaller, cheaper model is usually enough for interface text with good context. Dialogue and jokes deserve the stronger one, and a second look.

## Merge rules

An answer is written only if the source text and the current translation are both still what they were when the chunk was made.

| Held back as | What happened | What to do |
|---|---|---|
| a check name | the text fails an error-level check | fix the answer, merge again |
| `no-answer`, `unknown-id` | ids missing or invented | complete the answer file |
| `source-changed` | someone edited the source text meanwhile | make a new chunk; the old claim has lapsed |
| `already-changed` | someone else translated it meanwhile; theirs stays | compare by hand if yours was better |
| `conflict` | two answer files disagree; neither is written | delete one answer |

Without `--partial`, any hold except `already-changed` stops the whole write. Each file is replaced in one step, so a crash leaves either the old or the new file, never half of one. Before replacing it, the script reads its own output back and refuses to write if any other entry would change.
