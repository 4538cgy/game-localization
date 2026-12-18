"""Several translators at once must never lose or overwrite each other's work."""
import json
import subprocess
import sys
import unittest

from helpers import ProjectCase, SCRIPTS


class Walkthrough(ProjectCase):
    """The steps in the README, in order."""

    def test_readme(self):
        self.copy("lantern-harbor")
        self.assertEqual(self.data("status")[0]["missing"], 5)
        self.assertEqual(self.data("status")[0]["stale"], 1)
        report = self.data("extract")
        self.assertEqual([h["text"] for h in report["hardcoded"]], ["Only a few left!"])
        self.assertEqual(len(report["dynamic"]), 1)
        self.l10n("chunk", "ja", "--write")
        answer = self.root / "l10n-work" / "ja-001.out.json"
        answer.write_bytes((self.root / "answers" / "ja-001.out.json").read_bytes())
        before = (self.root / "locales" / "ja.json").read_bytes()
        code, out, _ = self.l10n("merge", answer, "--write")
        self.assertEqual(code, 1)
        self.assertIn("missing {cost}", out)
        self.assertEqual((self.root / "locales" / "ja.json").read_bytes(), before)
        answer.write_text(answer.read_text(encoding="utf-8").replace("{コスト}", "{cost}"), encoding="utf-8")
        self.assertEqual(self.l10n("merge", answer, "--write")[0], 0)
        self.assertEqual(self.l10n("check")[0], 0)
        self.assertEqual(self.l10n("status")[0], 0)
        self.assertIn("Please confirm the tone", self.l10n("review", "ja")[1])


class Chunks(ProjectCase):
    def start(self, count=6, **config):
        self.project({f"k{i}": f"Source line {i}" for i in range(count)}, {"de": {}}, **config)

    def keys(self, chunk):
        return [i["key"] for i in self.read(f"l10n-work/{chunk}.in.json")["items"]]

    def test_no_string_is_handed_out_twice(self):
        self.start()
        self.l10n("chunk", "de", "--max-items", "2", "--write")
        self.l10n("chunk", "de", "--max-items", "2", "--write")
        chunks = sorted(p.name for p in (self.root / "l10n-work").iterdir())
        self.assertEqual(len(chunks), 3)
        keys = [k for c in chunks for k in self.keys(c.removesuffix(".in.json"))]
        self.assertEqual(sorted(keys), [f"k{i}" for i in range(6)])

    def test_deleting_a_chunk_releases_it(self):
        self.start()
        self.l10n("chunk", "de", "--write")
        (self.root / "l10n-work" / "de-001.in.json").unlink()
        self.assertEqual(self.data("chunk", "de")["already_handed_out"], 0)

    def test_dry_run_writes_nothing(self):
        self.start()
        self.l10n("chunk", "de")
        self.assertFalse((self.root / "l10n-work").exists())

    def test_plural_forms_stay_together_with_examples(self):
        source = {"a": "Some text", "c_one": "{n} coin", "c_other": "{n} coins"}
        self.project(source, {"ru": {}}, plural_suffixes=True)
        self.l10n("chunk", "ru", "--max-items", "2", "--write")
        items = self.read("l10n-work/ru-002.in.json")["items"]
        self.assertEqual([i["key"] for i in items], ["c_one", "c_few", "c_many"])
        self.assertIn("2, 3, 4", items[1]["plural"])

    def test_flagged_strings_can_be_handed_out_and_fixed(self):
        self.project({"a": "Hi {name}", "b": "Open door"}, {"de": {"a": "Hallo", "b": "Tür öffnen"}})
        self.assertEqual(self.data("chunk", "de")["pending"], 0)
        self.l10n("chunk", "de", "--include", "flagged", "--write")
        item, = self.read("l10n-work/de-001.in.json")["items"]
        self.assertEqual((item["key"], item["why"], item["current"]), ("a", "flagged: missing {name}", "Hallo"))
        self.assertEqual(self.l10n("merge", self.answer("de-001", {"1": "Hallo {name}"}), "--write")[0], 0)
        self.assertEqual(self.read("de.json")["a"], "Hallo {name}")

    def test_stale_item_shows_old_source(self):
        self.project({"a": "Open"}, {"de": {"a": "Öffnen"}})
        self.l10n("stamp", "--write")
        self.save("en.json", {"a": "Open the gate"})
        self.l10n("chunk", "de", "--write")
        item = self.read("l10n-work/de-001.in.json")["items"][0]
        self.assertEqual((item["why"], item["old_source"], item["current"]), ("stale", "Open", "Öffnen"))


class Merge(ProjectCase):
    def start(self):
        self.project({"a": "Open door", "b": "Close door", "c": "Lock door"}, {"de": {}})
        self.l10n("chunk", "de", "--write")

    def reasons(self, *args):
        return {(h["key"], h["reason"]) for h in self.data("merge", *args)["held"]}

    def test_someone_elses_translation_is_kept(self):
        self.start()
        path = self.answer("de-001", {"1": "Tür öffnen", "2": "Tür schließen", "3": "Tür sperren"})
        self.save("de.json", {"a": "Tür auf"})  # written while the translator was busy
        self.assertEqual(self.reasons(path, "--write"), {("a", "already-changed")})
        self.assertEqual(self.read("de.json"), {"a": "Tür auf", "b": "Tür schließen", "c": "Tür sperren"})

    def test_changed_source_is_refused(self):
        self.start()
        self.save("en.json", {"a": "Open gate", "b": "Close door", "c": "Lock door"})
        path = self.answer("de-001", {"1": "Tür öffnen", "2": "Tür schließen", "3": "Tür sperren"})
        self.assertEqual(self.reasons(path, "--write", "--partial"), {("a", "source-changed")})
        self.assertNotIn("a", self.read("de.json"))

    def test_missing_unknown_and_empty_answers(self):
        self.start()
        path = self.answer("de-001", {"1": "Tür öffnen", "2": "", "9": "?"})
        self.assertEqual(self.reasons(path, "--write"), {("", "unknown-id"), ("b", "no-answer"), ("c", "no-answer")})
        self.assertEqual(self.read("de.json"), {})

    def test_two_answers_for_one_string_store_neither(self):
        self.start()
        twin = self.read("l10n-work/de-001.in.json") | {"chunk": "de-002"}
        self.save("l10n-work/de-002.in.json", twin)
        one = self.answer("de-001", {"1": "Tür öffnen", "2": "Tür schließen", "3": "Tür sperren"})
        two = self.answer("de-002", {"1": "Tür auf", "2": "Tür schließen", "3": "Tür sperren"})
        self.assertEqual(self.reasons(one, two, "--write", "--partial"), {("a", "conflict")})
        self.assertEqual(self.read("de.json"), {"b": "Tür schließen", "c": "Tür sperren"})

    def test_a_missing_glyph_is_reported_but_does_not_hold_back_good_text(self):
        self.save("atlas.txt", "Türöfne")
        self.project({"a": "Open door"}, {"de": {}}, fonts={"de": {"chars": ["atlas.txt"]}})
        self.l10n("chunk", "de", "--write")
        report = self.data("merge", self.answer("de-001", {"1": "Tür aufmachen"}), "--write")
        self.assertEqual((report["written"], report["missing_glyphs"]), (True, {"de": list("aumch")}))
        self.assertEqual(self.l10n("charset", "de", "--missing")[1].strip(), "achmu")
        self.assertEqual(self.found(), {("de", "a", "glyph")})

    def test_merging_twice_changes_nothing(self):
        self.start()
        path = self.answer("de-001", {"1": "Tür öffnen", "2": "Tür schließen", "3": "Tür sperren"})
        self.assertEqual(self.l10n("merge", path, "--write")[0], 0)
        before = (self.root / "de.json").read_bytes()
        self.assertEqual(self.l10n("merge", path, "--write")[0], 0)
        self.assertEqual((self.root / "de.json").read_bytes(), before)

    def test_answer_next_to_the_wrong_chunk(self):
        self.start()
        self.save("l10n-work/de-001.out.json", {"chunk": "de-007", "translations": {}})
        self.assertEqual(self.l10n("merge", self.root / "l10n-work" / "de-001.out.json")[0], 2)

    def test_parallel_merges_lose_nothing(self):
        count = 24
        self.project({f"k{i}": f"Source line {i}" for i in range(count)}, {"de": {}})
        self.l10n("chunk", "de", "--max-items", "3", "--write")
        running = []
        for i in range(count // 3):
            items = self.read(f"l10n-work/de-{i + 1:03d}.in.json")["items"]
            path = self.answer(f"de-{i + 1:03d}", {x["id"]: "Zeile " + x["key"] for x in items})
            running.append(subprocess.Popen([sys.executable, str(SCRIPTS / "l10n.py"), "merge", str(path), "--write",
                                             "--config", str(self.config)], stdout=subprocess.DEVNULL))
        self.assertEqual([p.wait() for p in running], [0] * len(running))
        self.assertEqual(self.read("de.json").keys(), {f"k{i}" for i in range(count)})
        self.assertEqual(len(self.read("l10n.state.json")["seen"]["de"]["main"]), count)
        self.assertFalse((self.root / "l10n.state.json.lock").exists())


class SourceAsKey(ProjectCase):
    def test_edited_source_text_is_paired_with_its_old_translation(self):
        self.copy("formats/source-key")
        self.l10n("extract", "--write", "--prune")
        self.assertIn("물이 {0}초 뒤에 끓습니다", self.read("lang/ko.json"))
        self.assertEqual(self.read("lang/ko.json")["메뉴::차"], "차")
        self.l10n("chunk", "en", "--write")
        item = next(i for i in self.read("l10n-work/en-001.in.json")["items"] if "{0}" in i["source"])
        self.assertEqual(item["current"], "Water boils in {0}s")
        self.l10n("prune", "--write")
        self.assertEqual(self.read("lang/en.json"), {"메뉴::차": "Tea", "탈것::차": "Car"})

    def test_prune_refuses_when_extraction_looks_wrong(self):
        self.copy("formats/source-key")
        config = self.read("l10n.config.json")
        config["extract"] = [{"include": ["nowhere/*.cs"], "lexer": "csharp", "calls": ["L\\.T"]}]
        self.save("l10n.config.json", config)
        code, _, err = self.l10n("extract", "--write", "--prune")
        self.assertEqual((code, "refused" in err), (2, True))


class Pseudo(ProjectCase):
    def test_pseudo_text_keeps_placeholders_and_tags(self):
        self.project({"k": "Open <b>{name}</b>"}, {"de": {}})
        self.l10n("pseudo", "--write")
        text = self.read("qps-ploc.json")["k"]
        self.assertIn("<b>{name}</b>", text)
        self.assertTrue(text.startswith("⟦") and text.endswith("⟧") and "Open" not in text)


if __name__ == "__main__":
    unittest.main()
