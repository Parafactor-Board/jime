import json
import tempfile
import unittest
from pathlib import Path

from phrases import PhraseTables, Phrases, number_word, spell_numbers


class NumberWordTest(unittest.TestCase):
    def test_cardinals(self):
        cases = {0: "nulla", 1: "egy", 2: "kettő", 10: "tíz", 12: "tizenkettő", 20: "húsz", 23: "huszonhárom",
                 64: "hatvannégy", 100: "száz", 222: "kétszázhuszonkettő", 1000: "ezer", 2026: "kétezer-huszonhat"}
        for n, word in cases.items():
            self.assertEqual(number_word(n), word)

    def test_attributive_and_instrumental(self):
        self.assertEqual(number_word(2, "jelzős"), "két")
        self.assertEqual(number_word(12, "jelzős"), "tizenkét")
        self.assertEqual(number_word(1, "vel"), "eggyel")
        self.assertEqual(number_word(3, "vel"), "hárommal")
        self.assertEqual(number_word(20, "vel"), "hússzal")
        self.assertEqual(number_word(2, "szám"), "2")


class SpellNumbersTest(unittest.TestCase):
    def test_sentence_end_number_is_not_an_ordinal(self):
        self.assertEqual(spell_numbers("A fenyegetés ennyivel nő: 3."), "A fenyegetés ennyivel nő: három.")

    def test_instrumental_suffix(self):
        self.assertEqual(spell_numbers("1-gyel nő az ismeret."), "Eggyel nő az ismeret.")
        self.assertEqual(spell_numbers("Kapsz annyit. 2-vel nő az ismeret."), "Kapsz annyit. Kettővel nő az ismeret.")

    def test_codes_and_versions_stay(self):
        for text in ["Arnor csontjai, F.1.", "Helyezd le a 4A lapkát.", "v1.2.0.", "Fenyegetés 3/64.",
                     "Kapsz 2 lelkesedést."]:
            self.assertEqual(spell_numbers(text), text)


class PhrasesTest(unittest.TestCase):
    def tables(self, data):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.dir = Path(d.name)
        path = self.dir / "sablon" / "hu" / "kifejezesek.json"
        path.parent.mkdir(parents=True)
        path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        return PhraseTables(self.dir / "sablon", self.dir / "egyeni")

    def table(self, data):
        return self.tables(data).get("hu")

    def test_required_clues(self):
        ph = self.table({"Szükséges nyomok: {n}.": "{n:jelzős} szükséges nyom kell."})
        self.assertEqual(ph.apply("1-gyel nő az ismeret. Szükséges nyomok: 2."),
                         "Eggyel nő az ismeret. Két szükséges nyom kell.")

    def test_unknown_text_only_gets_numbers_spelled(self):
        ph = self.table({})
        self.assertEqual(ph.apply("Szükséges nyomok: 2."), "Szükséges nyomok: kettő.")

    def test_set_saves_and_applies(self):
        ph = self.table({})
        ph.set("+{n} Ismeret.", "Plusz {n:jelzős} ismeret.")
        self.assertEqual(ph.apply("+2 Ismeret."), "Plusz két ismeret.")
        self.assertIn("+{n} Ismeret.", json.loads(ph.custom_file.read_text(encoding="utf-8")))

    def test_template_off_and_back(self):
        ph = self.table({"Szükséges nyomok: {n}.": "{n:jelzős} szükséges nyom kell."})
        self.assertEqual(ph.rows(), [("Szükséges nyomok: {n}.", "{n:jelzős} szükséges nyom kell.", "sablon")])
        ph.remove("Szükséges nyomok: {n}.")
        self.assertEqual(ph.rows()[0][2], "kikapcsolva")
        self.assertEqual(ph.apply("Szükséges nyomok: 2."), "Szükséges nyomok: kettő.")
        ph.revert("Szükséges nyomok: {n}.")
        self.assertEqual(ph.apply("Szükséges nyomok: 2."), "Két szükséges nyom kell.")
        template = json.loads(ph.template_file.read_text(encoding="utf-8"))
        self.assertEqual(list(template), ["Szükséges nyomok: {n}."])

    def test_other_language_keeps_digits(self):
        tables = self.tables({"Szükséges nyomok: {n}.": "{n:jelzős} szükséges nyom kell."})
        en = tables.get("en")
        self.assertEqual(en.rows(), [])
        self.assertEqual(en.apply("Threat increases by 3."), "Threat increases by 3.")
        en.set("Threat increases by {n}.", "The threat grows by {n}.")
        self.assertEqual(en.apply("Lore increases by 1. Threat increases by 3."),
                         "Lore increases by 1. The threat grows by 3.")
        self.assertEqual(tables.get("hu").apply("Threat increases by 3."), "Threat increases by három.")

    def test_shipped_table_loads(self):
        ph = Phrases("hu")
        self.assertEqual(ph.apply("A fenyegetés ennyivel nő: 3."), "A fenyegetés hárommal nő.")


if __name__ == "__main__":
    unittest.main()
