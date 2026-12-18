"""Does the checker catch what it claims, and stay quiet on correct text?"""
import json
import unittest

from helpers import ProjectCase, tiny_font


class PlantedMistakes(ProjectCase):
    def test_every_planted_mistake_is_found_and_nothing_else(self):
        self.copy("broken")
        planted = {(m["locale"], m["key"], m["check"]) for m in self.read("expected.json")}
        self.assertEqual(self.found(), planted)

    def test_exit_codes_and_filters(self):
        self.copy("broken")
        self.assertEqual(self.l10n("check")[0], 1)
        self.assertEqual(self.l10n("check", "ko")[0], 0)  # warnings only
        self.assertEqual(self.l10n("check", "ko", "--fail-on", "warning")[0], 1)
        self.assertEqual({c for _, _, c in self.found("--only", "tag")}, {"tag"})

    def test_planted_list_covers_the_documented_checks(self):
        from l10n_core.checks import SEVERITY
        planted = {m["check"] for m in json.loads((self.copy("broken") / "expected.json").read_text(encoding="utf-8"))}
        elsewhere = {"leftover-script", "file"}  # need another source language or a broken file; tested below
        self.assertEqual(planted | elsewhere, set(SEVERITY))


class Placeholders(ProjectCase):
    def test_moved_numbered_placeholders_are_fine(self):
        self.assertEqual(self.checks("{0} of {1}", "von {1} sind {0}"), set())
        self.assertEqual(self.checks("%1$s hits %2$d", "%2$d von %1$s"), set())

    def test_missing_renamed_and_full_width(self):
        for bad in ("Hallo", "Hallo {nombre}", "Hallo ｛name｝"):
            self.assertIn("placeholder", self.checks("Hello {name}", bad), bad)

    def test_unnumbered_printf_must_keep_order(self):
        self.assertIn("placeholder-order", self.checks("%s has %d", "%d hat %s"))

    def test_escaped_braces_and_percent_are_not_placeholders(self):
        self.assertEqual(self.checks("Use {{0}} at 50%% speed", "Nutze {{0}} bei 50%% Tempo"), set())
        self.assertEqual(self.checks("100% safe", "100% sicher"), set())

    def test_stray_brace(self):
        self.assertIn("placeholder", self.checks("Day {0}", "Tag {0}}"))

    def test_repeating_a_name_is_only_a_warning(self):
        self.project({"k": "Hi {name}"}, {"de": {"k": "{name}, hallo {name}"}})
        self.assertEqual([f["severity"] for f in self.data("check", "--only", "placeholder")["findings"]], ["warning"])

    def test_web_styles(self):
        self.assertIn("placeholder", self.checks("Hi {{name}}", "Hallo {name}", placeholders=["double-brace"]))
        self.assertIn("placeholder", self.checks("Hi ${user.name}", "Hallo", placeholders=["dollar"]))

    def test_singular_may_drop_the_number_but_not_add_one(self):
        source = {"c_one": "{n} coin", "c_other": "{n} coins"}
        self.project(source, {"de": {"c_one": "Eine Münze", "c_other": "{n} Münzen"}}, plural_suffixes=True)
        self.assertEqual(self.found(), set())
        self.project(source, {"de": {"c_one": "Eine Münze", "c_other": "Münzen"}}, plural_suffixes=True)
        self.assertEqual(self.found(), {("de", "c_other", "placeholder")})

    def test_russian_one_also_means_twenty_one(self):
        table = {"c_one": "Одна монета", "c_few": "{n} монеты", "c_many": "{n} монет"}
        self.project({"c_one": "{n} coin", "c_other": "{n} coins"}, {"ru": table}, plural_suffixes=True)
        finding = self.data("check")["findings"][0]
        self.assertEqual((finding["key"], "21" in finding["message"]), ("c_one", True))


class Icu(ProjectCase):
    def icu(self, source, value, locale):
        return self.checks(source, value, locale, placeholders=["icu"])

    def test_plural_branches_follow_the_language(self):
        source = "{n, plural, one {# cat} other {# cats}}"
        self.assertEqual(self.icu(source, "{n, plural, other {猫 # 匹}}", "ja"), set())
        self.assertIn("plural-forms", self.icu(source, "{n, plural, one {# кот} other {# кота}}", "ru"))
        self.assertEqual(self.icu(source, "{n, plural, one {# кот} few {# кота} many {# котов} other {# кота}}", "ru"), set())
        self.assertIn("plural-forms", self.icu(source, "{n, plural, one {猫} other {猫 # 匹}}", "ja"))

    def test_broken_syntax_lost_names_and_changed_choices(self):
        self.assertIn("placeholder", self.icu("Hi {name}", "Hallo {name", "de"))
        self.assertIn("placeholder", self.icu("{n, plural, one {{who}} other {{who}}}", "{n, plural, one {a} other {b}}", "de"))
        self.assertIn("placeholder", self.icu("{g, select, a {x} other {y}}", "{g, select, b {x} other {z}}", "de"))

    def test_quoted_braces(self):
        self.assertEqual(self.icu("Press '{'x'}' now, it's {n}", "Drück '{'x'}' jetzt, {n}", "de"), set())

    def test_longest_branch_sets_the_width(self):
        from l10n_core.text import icu_longest
        self.assertEqual(icu_longest("{n, plural, one {# cat} other {# cats}}!"), "{n} cats!")


class Markup(ProjectCase):
    def test_tags(self):
        self.assertEqual(self.checks("<b>Hot</b> <i>tea</i>", "<i>Tee</i>, <b>heiß</b>"), set())
        self.assertIn("tag", self.checks("<color=#f00>Hot</color>", "<color=#f00>Heiß"))
        self.assertIn("tag", self.checks("<b>a</b><i>b</i>", "<b>a<i>b</b></i>"))
        self.assertEqual(self.checks("I <3 you <sprite name=\"cat\">", "Ich <3 dich <sprite name=\"cat\">"), set())

    def test_bbcode_is_opt_in_and_button_labels_are_left_alone(self):
        self.assertEqual(self.checks("[Open] it", "[Öffnen]"), set())
        self.assertIn("tag", self.checks("[b]x y[/b]", "x z", tags=["bbcode"]))


class Language(ProjectCase):
    def test_source_script_left_behind(self):
        config = {"source_locale": "ko", "key_mode": "id"}
        self.assertIn("leftover-script", self.checks("문을 여세요", "Open the 문", "en", **config))
        self.assertIn("leftover-script", self.checks("ひらく", "ひ开", "zh-CN", source_locale="ja"))
        self.assertNotIn("leftover-script", self.checks("開く", "打开", "zh-CN", source_locale="ja"))

    def test_chinese_variants(self):
        self.assertIn("locale-rule", self.checks("Start battle", "开始戰鬥", "zh-TW"))
        self.assertEqual(self.checks("Start battle", "開始戰鬥", "zh-TW"), set())
        self.assertIn("locale-rule", self.checks("Start battle", "開始战斗", "zh-Hans"))

    def test_project_can_add_and_switch_off_rules(self):
        formal = {"de": [{"id": "formal", "pattern": "\\bSie\\b", "message": "use du", "severity": "error"}]}
        self.assertIn("locale-rule", self.checks("You win", "Sie gewinnen", locale_rules=formal))
        off = {"ko": [{"id": "particle", "pattern": "x", "severity": "off"}]}
        self.assertEqual(self.checks("Got {item}", "{item}를 얻음", "ko", locale_rules=off), set())

    def test_same_word_in_both_languages_can_be_allowed(self):
        self.assertIn("untranslated", self.checks("Wiki", "Wiki"))
        self.assertEqual(self.checks("Wiki", "Wiki", allow=[{"check": "untranslated", "source": "^Wiki$"}]), set())
        self.assertEqual(self.checks("{0} / {1}", "{0} / {1}"), set())  # nothing to translate

    def test_empty_translation_only_where_allowed(self):
        self.assertIn("missing", self.checks("the", ""))
        self.assertEqual(self.checks("the", "", allow_empty=["^the$"]), set())


class Glossary(ProjectCase):
    def glossary(self, rows, source, value, locale="de"):
        self.save("g.csv", "source,locale,target,accept,avoid,status,note\n" + rows)
        return self.checks(source, value, locale, glossary="g.csv")

    def test_whole_words_case_and_alternatives(self):
        self.assertEqual(self.glossary("ore,de,Erz,,,,\n", "Explore the cave", "Erkunde die Höhle"), set())
        self.assertIn("glossary", self.glossary("ore,de,Erz,,,,\n", "Find Ore", "Finde Gestein"))
        self.assertEqual(self.glossary("Might,de,Kraft,,,,\n", "You might win", "Vielleicht gewinnst du"), set())
        self.assertEqual(self.glossary("ore,de,Erz,Gestein,,,\n", "Find ore", "Finde Gestein"), set())

    def test_longest_term_wins(self):
        rows = "Oil,de,Öl,,,,\nOil Lamp,de,Laterne,,,,\n"
        self.assertEqual(self.glossary(rows, "Oil Lamp", "Laterne"), set())

    def test_draft_terms_only_warn(self):
        self.glossary("ore,de,Erz,,,draft,\n", "Find ore", "Finde Gestein")
        self.assertEqual(self.data("check")["count"], {"info": 0, "warning": 1, "error": 0})

    def test_single_syllable_terms_match_only_alone(self):
        self.save("g.csv", "source,locale,target\n금,en,Gold\n")
        config = {"source_locale": "ko", "glossary": "g.csv"}
        self.assertEqual(self.checks("지금 시작", "Start now", "en", **config), set())
        self.assertIn("glossary", self.checks("금", "Money", "en", **config))


class Width(ProjectCase):
    def box(self, value, locale="de", **context):
        self.save("c.csv", ",".join(["key", *context]) + "\n" + ",".join(["k", *map(str, context.values())]) + "\n")
        return self.checks("Source text", value, locale, context="c.csv")

    def test_limits(self):
        self.assertIn("overflow", self.box("Ein ziemlich langer Text", max_width=8))
        self.assertEqual(self.box("Ein ziemlich langer Text", max_width=8, lines=3), set())
        self.assertIn("overflow", self.box("Ein ziemlich langer Text", max_width=8, lines=1))
        self.assertIn("overflow", self.box("Donaudampfschiff", max_width=5, lines=4))  # one word cannot wrap
        self.assertIn("overflow", self.box("zwölf Zeichen", max_chars=12))

    def test_japanese_wraps_anywhere_but_not_before_punctuation(self):
        from l10n_core.width import wrap
        self.assertEqual(wrap("あいうえおか", 3), [3, 3])
        self.assertEqual(wrap("あいう。えお", 3), [2, 3, 1])

    def test_placeholders_count_with_sample_values_and_tags_do_not(self):
        self.save("c.csv", "key,max_width\nk,6\n")
        self.assertIn("overflow", self.checks("{name} won", "{name}!", context="c.csv", samples={"name": "Maximiliana III"}))
        self.assertEqual(self.checks("<b>x y</b>", "<b>z y</b>", context="c.csv"), set())

    def test_real_font_widths_and_missing_glyphs(self):
        (self.root / "f.ttf").write_bytes(tiny_font({"A": 2000, "B": 100, "漢": 1000, "😀": 1200}))
        fonts = {"de": {"files": ["f.ttf"]}}
        self.save("c.csv", "key,max_width\nk,3\n")
        self.assertIn("overflow", self.checks("x y", "AA", context="c.csv", fonts=fonts))
        self.assertEqual(self.checks("x y", "BBBBBBBB", context="c.csv", fonts=fonts), set())
        self.assertEqual(self.checks("x y", "漢😀", fonts=fonts), set())
        self.assertIn("glyph", self.checks("x y", "ABC", fonts=fonts))

    def test_font_problems_are_explained(self):
        (self.root / "f.woff2").write_bytes(b"wOF2" + b"\0" * 40)
        self.project({"k": "a b"}, {"de": {"k": "c"}}, fonts={"de": {"files": ["f.woff2"]}})
        code, _, err = self.l10n("check")
        self.assertEqual(code, 2)
        self.assertIn("compressed web font", err)


class LessNoise(ProjectCase):
    """Each of these was a false alarm on a real project of about 20,000 strings."""

    def test_japanese_may_drop_an_edge_space(self):
        self.assertEqual(self.checks(" joined!", "が合流！", "ja"), set())
        self.assertIn("edge-space", self.checks(" joined!", "ist da!", "de"))

    def test_growth_is_reported_for_labels_only(self):
        self.assertIn("overflow-risk", self.checks("Save", "Spielstand jetzt speichern"))
        self.assertEqual(self.checks("Keep the light on tonight", "Lass das Licht die ganze lange Nacht hindurch bitte unbedingt brennen"), set())

    def test_source_keys_without_letters_need_no_entry(self):
        source = {"{0} / {1}": "{0} / {1}", "Open": "Open"}
        self.project(source, {"de": {}}, key_mode="source")
        self.assertEqual(self.found(), {("de", "Open", "missing")})
        self.project(source, {"de": {}}, key_mode="id")
        self.assertEqual(len(self.found()), 2)


class Stale(ProjectCase):
    def test_source_edit_marks_old_translations(self):
        self.project({"a": "Open", "b": "Close"}, {"de": {"a": "Öffnen", "b": "Zu"}})
        self.l10n("stamp", "--write")
        self.assertEqual(self.found(), set())
        self.save("en.json", {"a": "Open the gate", "b": "Close"})
        self.assertEqual(self.found(), {("de", "a", "stale")})
        self.l10n("stamp", "--write")  # must not hide a known stale string
        self.assertEqual(self.found(), {("de", "a", "stale")})
        self.l10n("stamp", "--key", "a", "--write")
        self.assertEqual(self.found(), set())

    def test_stamp_without_write_changes_nothing(self):
        self.project({"a": "Open"}, {"de": {"a": "Öffnen"}})
        before = sorted(p.name for p in self.root.iterdir())
        self.l10n("stamp")
        self.assertEqual(sorted(p.name for p in self.root.iterdir()), before)


class BrokenFiles(ProjectCase):
    def test_duplicate_keys(self):
        self.project({"a": "One thing"}, {"de": {}})
        self.save("de.json", '{"a": "Eins", "a": "Ein Ding"}')
        self.assertEqual(self.found(), {("de", "a", "file")})

    def test_clear_errors(self):
        self.project({"a": "x"}, {"de": {}})
        self.save("de.json", "{oops")
        code, _, err = self.l10n("check")
        self.assertEqual((code, "de.json" in err), (2, True))
        (self.root / "de.json").write_bytes("{\"a\": \"é\"}".encode("latin-1"))
        self.assertIn("not UTF-8", self.l10n("check")[2])
        self.save("l10n.config.json", {"locale": []})
        self.assertIn("unknown setting", self.l10n("check")[2])


if __name__ == "__main__":
    unittest.main()
