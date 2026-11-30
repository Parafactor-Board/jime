"""Tests for the pronunciation lexicon."""

import json
import tempfile
import unittest
from pathlib import Path

from pronounce import Lexicon, Lexicons, looks_foreign, suggest


class SuggestTest(unittest.TestCase):
    def test_names(self):
        for word, said in [("Thranduil", "Tranduil"), ("Eadris", "Eadrisz"), ("Calembel", "Kalembel"),
                           ("Triwath", "Trivat"), ("Khazad-dûm", "Kazad-dúm"), ("Yenna", "Jenna"),
                           ("Osgiliath", "Oszgiliat"), ("Eärnur", "Earnur")]:
            self.assertEqual(suggest(word), said)

    def test_hungarian_parts_stay(self):
        self.assertEqual(suggest("Gondorhoz"), "Gondorhoz")
        self.assertEqual(suggest("Kék-hegység"), "Kék-hegység")
        self.assertEqual(suggest("Esthajnal"), "Esthajnal")
        self.assertFalse(looks_foreign("Kék-hegység"))
        self.assertFalse(looks_foreign("Gondorhoz"))
        self.assertTrue(looks_foreign("Thranduil"))


class LexiconTest(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.dir = Path(d.name)
        hu = self.dir / "sablon" / "hu"
        hu.mkdir(parents=True)
        (hu / "kiejtes_jeloltek.txt").write_text("10\tEadris\n5\tSuhatag\n3\tDís\n2\tRose\n", encoding="utf-8")
        (hu / "kiejtes.json").write_text(json.dumps({"Suhatag": None, "Rose": "Róz"}), encoding="utf-8")
        self.lexicons = Lexicons(self.dir / "sablon", self.dir / "egyeni")
        self.lx = self.lexicons.get("hu")

    def test_apply(self):
        self.assertEqual(self.lx.apply("Eadrisnek szól, Eadrisszel megy."), "Eadrisznek szól, Eadrisszel megy.")
        self.assertEqual(self.lx.apply("A Suhatag felé."), "A Suhatag felé.")
        self.assertEqual(self.lx.apply("Rose int."), "Róz int.")

    def test_short_stem_needs_whole_word(self):
        self.assertEqual(self.lx.apply("Dís szól. Díszes kapu."), "Dísz szól. Díszes kapu.")

    def test_set_and_clear(self):
        self.lx.set("Eadris", None)
        self.assertEqual(self.lx.apply("Eadris"), "Eadris")
        self.assertEqual(self.lx.status("Eadris"), ("egyéni", "Eadris"))
        self.lx.clear("Eadris")
        self.assertEqual(self.lx.apply("Eadris"), "Eadrisz")
        self.assertEqual(self.lx.status("Eadris"), ("automatikus", "Eadrisz"))

    def test_custom_overrides_template_and_keeps_it(self):
        self.lx.set("Rose", "Rózi")
        self.assertEqual(self.lx.apply("Rose int."), "Rózi int.")
        self.assertEqual(self.lx.status("Rose"), ("egyéni", "Rózi"))
        custom = json.loads((self.dir / "egyeni" / "hu" / "kiejtes.json").read_text(encoding="utf-8"))
        self.assertEqual(custom, {"Rose": "Rózi"})
        template = json.loads((self.dir / "sablon" / "hu" / "kiejtes.json").read_text(encoding="utf-8"))
        self.assertEqual(template["Rose"], "Róz")
        self.lx.clear("Rose")
        self.assertEqual(self.lx.status("Rose"), ("sablon", "Róz"))

    def test_other_language_has_own_list_and_no_hungarian_rules(self):
        en = self.lexicons.get("en")
        self.assertEqual(en.words(), [])
        self.assertEqual(en.apply("Thranduil met Eadris in Khazad-dûm."), "Thranduil met Eadris in Khazad-dûm.")
        en.set("Eadris", "Ay-dris")
        self.assertEqual(en.apply("Eadris's sword."), "Ay-dris's sword.")
        self.assertEqual(self.lx.apply("Eadris"), "Eadrisz")
        self.assertTrue((self.dir / "egyeni" / "en" / "kiejtes.json").is_file())

    def test_shipped_hungarian_template_loads(self):
        lx = Lexicon("hu")
        self.assertEqual(lx.status("Rose"), ("sablon", "Róz"))
        self.assertIn("Eadris", lx.candidates)


if __name__ == "__main__":
    unittest.main()
