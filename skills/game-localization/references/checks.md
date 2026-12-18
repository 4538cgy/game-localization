# Checks

`check` reports these. Errors make the exit code 1 and hold back a merge (`glyph` only does the first). Warnings need a look. Info is a list to skim. Change a level with `severity`, accept a single case with `allow` (see [config.md](config.md#quieting-checks)).

| Check | Level | What it means | Usual cause and fix |
|---|---|---|---|
| `missing` | error | a string or plural form has no translation | translate it. Thousands at once: wrong path or locale code |
| `extra` | warning | the source table has no such key | the key was removed or renamed. Look for a rename, then `prune` |
| `stale` | warning | the source changed after translation, or PO marks it fuzzy | retranslate, or `stamp --key` if the meaning is the same |
| `file` | error | a key appears twice, a CSV row has too many cells | repair the file; parsers silently keep only one |
| `untranslated` | warning | identical to the source | translate, or `allow` if the word is the same |
| `leftover-script` | error | characters of the source language remain, such as Hangul in English | finish the translation |
| `leftover-words` | warning | three or four source words in a row remain | half-translated sentence, or a title that should be in the glossary |
| `placeholder` | error | lost, renamed, added or repeated placeholder; stray brace; broken ICU syntax | copy the placeholder exactly. Full-width `｛｝` is a common slip |
| `placeholder-order` | error | `%s` and `%d` swapped places | keep the order, or number them (`%2$s`) in the source too if the engine supports it |
| `placeholder-format` | warning | `{0:N0}` became `{0}` | usually a mistake; sometimes wanted for a language |
| `tag` | error | markup lost, added or badly nested | copy tags exactly. They may move with the word they mark |
| `structure` | error | the count of a `structure_chars` character changed | the code splits on it, so the count must match |
| `line-break` | warning | different number of line breaks | fine if the box allows it |
| `edge-space` | warning | space at start or end appears on one side only | the string is glued to another one; keep the space, better: merge the two strings |
| `plural-forms` | error | an ICU message lacks a form the language needs. Forms it never uses give a warning | see [languages.md](languages.md#plurals) |
| `bad-char` | error | replacement character, byte-order mark or control character | encoding damage; type the text again |
| `glyph` | error | no configured font has this character | extend the atlas or add a fallback font; `charset <locale> --missing` lists them all. Does not hold back a merge, because the text is right. Choose another character only for decoration such as ★ |
| `glossary` | error | an approved term was translated differently | use the term, or add the inflected form to `accept` |
| `glossary-avoid` | error | a ruled-out wording was used | use the approved term |
| `locale-rule` | warning | a rule for this language matched | read the message |
| `overflow` | error | wider, longer or more lines than the context allows | shorten; then widen the box |
| `overflow-near` | warning | over 90% of the width | look at the real screen |
| `overflow-risk` | info | a short label grew a lot and has no limit | add `max_width`, or look at the screen |
| `inconsistent` | info | one source text has several translations (id keys only) | right if the meanings differ, otherwise pick one |
| `same-target` | info | different short source texts got the same translation | a problem for names and menu items, fine elsewhere |

## Built-in language rules

| Language | Rule | Finds |
|---|---|---|
| `ko` | `particle` | a fixed particle right after a placeholder or tag, like `{name}를` |
| `ja` | `halfwidth-kana` | half-width katakana |
| `zh-Hant`, `zh-TW`, `zh-HK` | `simplified-char` | common Simplified characters. A short list, not a full converter |
| `zh-Hans`, `zh-CN`, `zh` | `traditional-char` | the reverse |
| `es` | `opening-mark` | a question or exclamation without `¿` or `¡` |

Add your own with `locale_rules`.

## How overflow is estimated

Tags are removed, placeholders are filled with sample values, and character widths are added up. With a font file the widths are the font's own. Without one they are averages: 1.0 em for Chinese, Japanese and Korean, about 0.55 for lower-case Latin. Letter spacing, kerning, outlines and automatic shrinking are not included. With `lines` above 1, text is wrapped word by word, or between characters in Chinese and Japanese.

This tells you where to look. It does not prove that text fits.

## What no check can tell

Wrong meaning, wrong tone, a joke that fails, a verb translated as a noun, a term that is technically allowed and still odd. Only a reader of the language finds those, ideally inside the game.
