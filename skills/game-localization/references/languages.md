# Language notes

Read the general part once, then the section for your target language. These notes cover what tends to break in games. They do not replace a native reader.

## Contents
- [Plurals](#plurals) · [Word order and glued strings](#word-order-and-glued-strings) · [Politeness and voice](#politeness-and-voice) · [Line breaks and fonts](#line-breaks-and-fonts)
- [Korean](#korean) · [Japanese](#japanese) · [Chinese](#chinese) · [German and other long languages](#german-and-other-long-languages) · [French, Spanish, Portuguese, Italian](#french-spanish-portuguese-italian) · [Slavic languages](#slavic-languages) · [Right-to-left languages](#right-to-left-languages) · [Thai and other languages without spaces](#thai-and-other-languages-without-spaces)

## Plurals

English has two forms. Japanese, Korean, Chinese, Thai and Vietnamese have one. Russian, Ukrainian and Polish need three for whole numbers, Arabic needs six. `count == 1 ? a : b` in code cannot serve them. Use what the project's library offers:

| System | How it looks | Setting |
|---|---|---|
| key suffixes (i18next) | `coins_one`, `coins_other` | `"plural_suffixes": true` |
| ICU messages | `{n, plural, one {# coin} other {# coins}}` | `"placeholders": ["icu"]` |
| gettext PO | `msgstr[0]`, `msgstr[1]` | `"format": "po"`; the count comes from the file header |
| none | one string for all numbers | reword: "Coins: {n}" works in every language |

Form names are grammatical, not numeric: Russian `one` is also used for 21 and 31, French `one` also for 0. So keep the number in the text unless the form can only mean that one number. The script's table comes from Unicode CLDR. It asks for the forms that whole numbers need, and tolerates the ones used only for fractions or millions.

Godot 4.6 and later can keep plural forms in CSV with a `?plural` column. This script preserves those rows but does not check them. Use PO if you want them checked.

## Word order and glued strings

`T("found") + item + T("in the fog")` fixes English order for everyone. Use one string with placeholders. Other forms of the same problem:

- A name inserted into a sentence may need an article, a case ending or agreement: "You found **a** {item}". Reword to keep the name apart: "Found: {item}".
- Adjectives built in: `T(color) + " " + T(weapon)`. Many languages change the adjective with the noun. Store whole names.
- Unnumbered `%s … %s` cannot change order. Use named or numbered placeholders. GDScript's `%` has no numbered form; use `"{item}".format({...})`.

## Politeness and voice

Decide once per language, write it in `style`, and keep it. Games often use two levels: one for the interface, one per character. Write down who is polite to whom: a servant and a king do not talk to each other alike. If the player character's gender is unknown, prefer wording that does not reveal it, or use a `select` message.

## Line breaks and fonts

- Remove manual line breaks from body text and let the box wrap. A break that is right in one language is wrong in the next. Keep them only where the layout needs them.
- Check that the engine applies East Asian line-breaking rules, so that 。 and 」 do not start a line. Unity's TextMeshPro has leading and following character lists in its settings.
- Chinese, Japanese and Korean share code points that should look different in each language. Use a font made for each, not one for all three.
- A new language usually needs a new font. Check the licence before bundling it, and measure the download size: full East Asian fonts are several megabytes each.

## Korean

- Particles depend on the last letter: 검**을**, 방패**를**. After a placeholder the form cannot be fixed. Use a helper in code (does the last syllable have a final consonant? special case: 으로 becomes 로 after ㄹ), or write 을(를), or reword: `획득: {item}`. The check `particle` finds the fixed ones.
- Interface labels are noun phrases without an ending. System messages use 합니다 or 해요 throughout; do not mix.
- Korean separates words with spaces and should wrap at spaces. Many engines break inside words by default.
- Translating *from* Korean: the subject is often missing. Find out who acts before choosing "you" or "they". Particles kept as separate strings become empty; list them in `allow_empty`.

## Japanese

- Labels: noun phrases. System messages: です・ます. Characters: first person (私, 僕, 俺…) and sentence endings carry personality, so set them per speaker in `voices`.
- No spaces between words, full-width punctuation（。、！？「」）. A space after ！ or ？ inside a line is customary, full width.
- Loanwords in katakana are long: "Settings" as 設定 is far shorter than セッティング. Prefer kanji words in tight boxes.
- Avoid furigana in brackets. Rare kanji in names may be absent from the font.

## Chinese

- Simplified (`zh-Hans`, `zh-CN`) and Traditional (`zh-Hant`, `zh-TW`) differ in vocabulary, not just in characters: 软件 and 軟體, 设置 and 設定. Do not convert one into the other without a review.
- Full-width punctuation. 「」 in Traditional, “” in Simplified. No spaces between words.
- Text gets shorter. Boxes can look empty, but rarely overflow. Small sizes suffer most: dense characters need more pixels than Latin ones.

## German and other long languages

- Short English labels grow most. IBM's figures, quoted by the [W3C](https://www.w3.org/International/articles/article-text-size), list an average expansion of 200 to 300% for English texts of up to 10 characters going into European languages.
- Compounds do not wrap: "Wiederherstellungspunkt" needs one line or a soft hyphen.
- Choose du or Sie for the whole game. A `locale_rules` entry can guard the choice. Nouns keep their capital letter even inside a sentence.

## French, Spanish, Portuguese, Italian

- French puts a space before `: ; ! ?`. Use a no-break space so the mark does not wrap alone, and check that the font has it.
- Spanish opens with ¿ and ¡. European and Latin American Spanish, and European and Brazilian Portuguese, differ in address and vocabulary. Pick one per locale code.
- Adjectives and participles agree with the gender of the item or player. Avoid "You are tired"-style strings with unknown gender.

## Slavic languages

- Three or more plural forms, and case endings on inserted names. "Attack {enemy}" needs another form of the name than the list does. Reword ("Target: {enemy}") or store the needed case as its own string.
- Past-tense verbs show the player's gender in Russian, Polish and others. Present tense or a noun phrase avoids it.

## Right-to-left languages

Arabic, Hebrew, Persian, Urdu. The script checks keys, placeholders, tags and the glossary here. It cannot judge display:

- **Letter joining.** Arabic letters change shape with their neighbours. If the text system has no shaping, each letter appears alone. Width estimates are too large for joined text.
- **Mixed direction.** A Latin name or a number inside right-to-left text can jump to the wrong place. Wrapping inserted values in isolate marks (U+2068 … U+2069) helps where the renderer supports them.
- **Layout.** Progress bars, back arrows, lists and text alignment are expected to mirror. Logos, media controls and maps are not.

Before accepting a right-to-left language, render one real sentence containing an inserted Latin name and a number, and compare it with the same sentence in a browser. In Unity, UI Toolkit's [Advanced Text Generator](https://docs.unity3d.com/Manual/ui-systems/language-direction.html) does shaping; check what your version and text component do. If the test fails, the engine work comes first, and no translation can fix it.

## Thai and other languages without spaces

Thai, Lao, Khmer and Burmese put no spaces between words, and correct wrapping needs a dictionary. The overflow estimate treats a Thai phrase as one unbreakable word, so it warns too often. Ask the translator for zero-width spaces (U+200B) at word boundaries if the engine has no dictionary. Vowel and tone marks stack, so lines need extra height.
