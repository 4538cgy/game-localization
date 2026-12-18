"""File formats survive a round trip, and the extractor reads real-looking code."""
import json
import os
import re
import unittest

from helpers import PLUGIN, ProjectCase, run
from l10n_core import L10nError
from l10n_core.adapters import Csv, FlatJson, NestedJson, Po
from l10n_core.extract import LEXERS, lex


class Json(unittest.TestCase):
    def test_keeps_order_indent_and_untouched_values(self):
        text = '{\n\t"b": "1",\n\t"a.x": "2",\n\t"n": 3\n}\n'
        new = FlatJson().render(text, "de", {"a.x": "é", "c": "4"}, ["b"])
        self.assertEqual(new, '{\n\t"a.x": "é",\n\t"n": 3,\n\t"c": "4"\n}\n')

    def test_nested_paths(self):
        adapter = NestedJson()
        text = '{"a": {"x.y": "1", "": "e"}, "l": ["p", {"q": "r"}]}'
        entries = adapter.parse(text, "de").entries
        self.assertEqual(entries, {"a.x\\.y": "1", "a.": "e", "l[0]": "p", "l[1].q": "r"})
        self.assertEqual(json.loads(adapter.render("", "de", entries)), json.loads(text))

    def test_nested_conflicts_are_refused(self):
        with self.assertRaises(L10nError):
            NestedJson().render('{"a": "text"}', "de", {"a.b": "x"})
        with self.assertRaises(L10nError):
            FlatJson().parse('{"a": {"b": "c"}}', "de")


class CsvFormat(unittest.TestCase):
    TEXT = 'keys,en,de\nA,"Hi, you","Hallo, du"\nB,"two\nlines",\n'

    def test_only_the_changed_cell_moves(self):
        new = Csv().render(self.TEXT, "de", {"B": "zwei\nZeilen"})
        self.assertEqual(new, 'keys,en,de\nA,"Hi, you","Hallo, du"\nB,"two\nlines","zwei\nZeilen"\n')

    def test_new_language_and_key(self):
        new = Csv().render(self.TEXT, "fr", {"A": "Salut", "C": "Trois"})
        self.assertEqual(Csv().parse(new, "fr").entries, {"A": "Salut", "B": "", "C": "Trois"})
        self.assertEqual(Csv().parse(new, "en").entries["B"], "two\nlines")

    def test_godot_context_and_plural_columns(self):
        text = "keys,?context,?plural,en,de\nAPPLE,,APPLES,apple,\n,,,apples,\nOPEN,door,,Open,\nOPEN,shop,,Open,\n"
        self.assertEqual(Csv().parse(text, "en").entries, {"APPLE": "apple", "door\x04OPEN": "Open", "shop\x04OPEN": "Open"})
        new = Csv().render(text, "de", {"shop\x04OPEN": "Geöffnet"})
        self.assertEqual(new, text.replace("shop,,Open,", "shop,,Open,Geöffnet"))

    def test_unity_headers_and_unquoted_comma(self):
        adapter = Csv({"key_column": "Key", "columns": {"de": "German(de)"}})
        parsed = adapter.parse("Key,Id,English(en),German(de)\nA,1,x,y\nB,2,a,b,c\n", "de")
        self.assertEqual(parsed.entries, {"A": "y", "B": "b"})
        self.assertEqual(len(parsed.problems), 1)


class PoFormat(ProjectCase):
    def test_changes_one_entry_and_clears_fuzzy(self):
        self.copy("formats/po")
        before = (self.root / "po" / "cs.po").read_text(encoding="utf-8")
        new = Po().render(before, "cs", {"The kettle is empty.": "Kotlík je \"prázdný\"."})
        self.assertIn('msgstr "Kotlík je \\"prázdný\\"."', new)
        self.assertNotIn("fuzzy", new)
        self.assertEqual(new.split("#: src/bag.c:20")[0], before.split("#: src/bag.c:20")[0])

    def test_plural_count_comes_from_the_header(self):
        self.copy("formats/po")
        self.assertEqual(self.found(), {("cs", "%d herb[2]", "missing"), ("cs", "The kettle is empty.", "stale")})

    def test_context_separates_same_words_and_new_file_gets_a_header(self):
        source = Po({"source_locale": "en"})
        template = 'msgid "Still"\nmsgstr ""\n\nmsgctxt "place"\nmsgid "Still"\nmsgstr ""\n'
        parsed = source.parse(template, "en")
        self.assertEqual(list(parsed.entries), ["Still", "place\x04Still"])
        new = Po().render("", "cs", {"place\x04Still": "Palírna\na sklad"}, source=parsed)
        self.assertIn("charset=UTF-8", new)
        self.assertEqual(Po().parse(new, "cs").entries, {"place\x04Still": "Palírna\na sklad"})


class CustomAdapter(ProjectCase):
    def test_example_adapter(self):
        self.copy("formats/custom-adapter")
        self.assertEqual(self.found(), {("it", "late", "missing")})
        self.l10n("chunk", "it", "--write")
        path = self.answer("it-001", {"1": "Troppo tardi.\nRiprova domani."})
        self.assertEqual(self.l10n("merge", path, "--write")[0], 0)
        text = (self.root / "lang" / "it.lang").read_text(encoding="utf-8")
        self.assertTrue(text.startswith("# Testo") and text.endswith("late=Troppo tardi.\\nRiprova domani.\n"))

    def test_the_adapter_in_the_documentation_works(self):
        guide = (PLUGIN / "skills/game-localization/references/adapters.md").read_text(encoding="utf-8")
        self.copy("formats/custom-adapter")
        self.save("lang_adapter.py", re.search(r"```python\n(.*?)```", guide, re.S)[1])
        self.l10n("chunk", "it", "--write")
        self.assertEqual(self.l10n("merge", self.answer("it-001", {"1": "Troppo tardi.\\nRiprova domani."}), "--write")[0], 0)
        self.assertIn("late=Troppo tardi.\\nRiprova domani.\n", (self.root / "lang" / "it.lang").read_text(encoding="utf-8"))

    def test_an_adapter_that_loses_entries_cannot_write(self):
        self.copy("formats/custom-adapter")
        source = (self.root / "lang_adapter.py").read_text(encoding="utf-8")
        (self.root / "lang_adapter.py").write_text(source.replace("lines.append(f\"{key}", "None if key == 'board' else lines.append(f\"{key}"), encoding="utf-8")
        self.l10n("chunk", "it", "--write")
        path = self.answer("it-001", {"1": "Troppo tardi.\nRiprova domani."})
        before = (self.root / "lang" / "it.lang").read_bytes()
        self.assertIn("would damage", self.l10n("merge", path, "--write")[2])
        self.assertEqual((self.root / "lang" / "it.lang").read_bytes(), before)


class Files(ProjectCase):
    def test_bom_and_crlf_survive(self):
        self.project({"a": "One", "b": "Two"}, {"de": {}})
        (self.root / "de.json").write_bytes(b'\xef\xbb\xbf{\r\n  "a": "Eins"\r\n}\r\n')
        self.l10n("chunk", "de", "--write")
        self.l10n("merge", self.answer("de-001", {"1": "Zwei"}), "--write")
        self.assertEqual((self.root / "de.json").read_bytes(), b'\xef\xbb\xbf{\r\n  "a": "Eins",\r\n  "b": "Zwei"\r\n}\r\n')

    def test_several_tables(self):
        self.project({}, {"de": {}}, files={"ui": "{locale}/ui.json", "story": "{locale}/story.json"})
        self.save("en/ui.json", {"a": "Open"})
        self.save("en/story.json", {"a": "Once upon a time"})
        self.save("de/ui.json", {"a": "Öffnen"})
        self.assertIn("story:a", self.l10n("check")[1])
        self.l10n("chunk", "de", "--write")
        self.l10n("merge", self.answer("de-001", {"1": "Es war einmal"}), "--write")
        self.assertEqual(self.read("de/story.json"), {"a": "Es war einmal"})


class Extract(ProjectCase):
    def literals(self, src, lang):
        return [(x.text, x.dynamic) for x in lex(src, LEXERS[lang])[0]]

    def test_csharp(self):
        src = r'''a = "x\"y"; // "no"
/* "no" */ b = @"c:\""q"""; c = $"n {(ok ? "in" : "out")} end"; d = '"'; e = """raw "quoted" """; f = "\uD55C";'''
        self.assertEqual(self.literals(src, "csharp"), [
            ('x"y', False), ('c:\\"q"', False), ('n {(ok ? "in" : "out")} end', True), ('raw "quoted" ', False), ("한", False)])

    def test_javascript_and_gdscript(self):
        self.assertEqual(self.literals("t('a'); `b ${c ? `d` : 'e'} f` // 'no'\n\"g\"", "javascript")[0], ("a", False))
        self.assertEqual(self.literals("x = 'a' # 'no'\ny = \"\"\"b\nc\"\"\"", "gdscript"), [("a", False), ("b\nc", False)])

    def scan(self, code, **rule):
        self.project({"a.b": "x", "c": "y", "d": "z"}, {"de": {}},
                     extract=[{"include": ["*.cs"], "lexer": "csharp", "calls": ["T", {"name": "Get", "arg": 1}], **rule}])
        self.save("x.cs", code)
        return self.data("extract")

    def test_calls(self):
        report = self.scan('T("a.b"); T(x ? "c" : "d"); Get("Table", "a.b"); T("e"); NotT("f"); string T(string s);')
        self.assertEqual((report["keys"], [n["key"] for n in report["new"]], report["dynamic"]), (4, ["e"], []))

    def test_dynamic_keys(self):
        self.assertEqual(len(self.scan('T("a" + x); T($"a{x}");')["dynamic"]), 2)

    def test_choices_inside_a_call(self):
        report = self.scan('T(id == "no" ? "c" : "d"); T(n switch { "no" => "a.b", _ => "c" }); T(new[] {"e", "f"}[i]); T(Look("no"));')
        self.assertEqual((report["keys"], [n["key"] for n in report["new"]], report["dynamic"]), (5, ["e", "f"], []))

    def test_key_kept_in_a_variable_counts_as_used(self):
        report = self.scan('string[] list = { "a.b", "c" }; foreach (var k in list) Show(T(k)); T("d");')
        self.assertEqual((report["unused"], report["hardcoded"], report["dynamic"]), ([], [], []))

    def test_hardcoded_text_and_opt_outs(self):
        code = ('A("Hello there"); Log("Not this one"); B("identifier"); C("Skip me too"); // l10n-ignore\n'
                'D($"You have {n} coins");')
        found = self.scan(code, ignore_calls=["Log"])["hardcoded"]
        self.assertEqual([(h["text"], h["built_at_run_time"]) for h in found], [("You have {n} coins", True)])
        found = self.scan(code.replace(" // l10n-ignore", ""), ignore_calls=["Log"], ignore_text=["^Skip"])["hardcoded"]
        self.assertEqual([h["text"] for h in found], ["Hello there", "You have {n} coins"])

    def test_non_latin_source_finds_single_words(self):
        self.project({"시작": "시작"}, {"en": {}}, source_locale="ko", key_mode="source",
                     extract=[{"include": ["*.cs"], "lexer": "csharp", "calls": ["T"]}])
        self.save("x.cs", 'T("시작"); Show("끝"); Show("id");')
        self.assertEqual([h["text"] for h in self.data("extract")["hardcoded"]], ["끝"])

    def test_init_writes_a_config_that_works_at_once(self):
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(self.root)
        self.assertIn('"source_locale"', run("init", "--preset", "godot")[1])
        self.assertEqual(list(self.root.iterdir()), [])
        self.assertEqual(run("init", "--preset", "godot", "--write")[0], 0)
        self.save("localization/strings.csv", "keys,en,ja\nA,Text here,\n")
        self.assertEqual(json.loads(run("status", "--json")[1])[0]["missing"], 1)
        self.assertEqual(run("init", "--preset", "godot", "--write")[0], 2)

    def test_a_missing_glossary_explains_itself(self):
        self.project({"a": "x"}, {"de": {"a": "y"}}, glossary="g.csv")
        self.assertIn("source,locale,target", self.l10n("check")[2])

    def test_presets_load_and_run(self):
        for path in (PLUGIN / "skills/game-localization/assets/presets").glob("*.json"):
            config = json.loads(path.read_text(encoding="utf-8")) | {"glossary": None, "context": None}
            self.save("l10n.config.json", config)
            self.config = self.root / "l10n.config.json"
            shared = path.stem == "godot"
            self.save(config["files"].replace("{locale}", "en"), "keys,en\nA,Text here\n" if shared else {"a": "Text here"})
            self.assertEqual(self.l10n("extract")[0], 0, path.name)

    def test_unity_scene_and_godot_scene_text(self):
        presets = PLUGIN / "skills/game-localization/assets/presets"
        config = json.loads((presets / "unity-csharp.json").read_text(encoding="utf-8")) | {"glossary": None, "context": None}
        self.save("l10n.config.json", config)
        self.config = self.root / "l10n.config.json"
        self.save("Assets/Localization/en.json", {"a": "x"})
        self.save("Assets/Main.unity", 'MonoBehaviour:\n  m_text: Start\n  m_Text: "\\uD55C\\uAE00"\n  m_text: \n  m_textInfo: no\n')
        self.save("Assets/Editor/Tool.cs", 'Show("Never shipped text");')
        self.assertEqual([h["text"] for h in self.data("extract")["hardcoded"]], ["Start", "한글"])


if __name__ == "__main__":
    unittest.main()
