"""Narration language: recognition, the sticky auto mode and the per-language text cleaning."""

import types
import unittest

import i18n
from language import NarrationLanguage, detect
from text_clean import Segment, message_segments

SAMPLES = {
    "hu": "Az út mentén egy öreg fa áll, és a lombja alatt valaki már vár rád.",
    "en": "The old road is empty, and you can hear the wind in the trees as you walk.",
    "de": "Der alte Weg ist leer, und du hörst den Wind in den Bäumen, während du gehst.",
    "fr": "Le vieux chemin est vide et vous entendez le vent dans les arbres pour la nuit.",
    "es": "El viejo camino está vacío y se oye el viento en los árboles por la noche.",
    "it": "La vecchia strada è vuota e si sente il vento tra gli alberi della notte, non c'è nessuno.",
    "pl": "Stara droga jest pusta i słychać wiatr w drzewach, ale nie ma tu nikogo.",
}


class DetectTest(unittest.TestCase):
    def test_each_language(self):
        for code, text in SAMPLES.items():
            self.assertEqual(detect(text), code, code)

    def test_short_labels_decide_nothing(self):
        for text in ("Kilépés", "OK", "Continue", "Weiter", ""):
            self.assertIsNone(detect(text))


class NarrationLanguageTest(unittest.TestCase):
    def test_auto_keeps_the_last_clear_language(self):
        lang = NarrationLanguage(types.SimpleNamespace(narration_language="auto"))
        self.assertEqual(lang.current(), i18n.language())
        self.assertEqual(lang.observe(SAMPLES["de"]), "de")
        self.assertIsNone(lang.observe("Weiter"))
        self.assertIsNone(lang.observe(SAMPLES["de"]))
        self.assertEqual(lang.current(), "de")

    def test_manual_choice_wins(self):
        lang = NarrationLanguage(types.SimpleNamespace(narration_language="fr"))
        self.assertIsNone(lang.observe(SAMPLES["en"]))
        self.assertEqual(lang.current(), "fr")

    def test_unknown_setting_means_auto(self):
        lang = NarrationLanguage(types.SimpleNamespace(narration_language="xx"))
        lang.observe(SAMPLES["pl"])
        self.assertEqual(lang.current(), "pl")


class OtherLanguageCleaningTest(unittest.TestCase):
    def test_stat_tests(self):
        cases = {
            "en": ("[i]A stone.[/i]\\n\\nTest \uf463; 2.", "Test Might 2."),
            "fr": ("[i]Une pierre.[/i]\\n\\nEffectuez un test \uf463\u00a0; 2.", "Effectuez un test Force 2."),
            "it": ("[i]Una pietra.[/i]\\n\\nEffettua una prova di \uf460 o \uf461: 3.",
                   "Effettua una prova di Saggezza o Spirito 3."),
            "de": ("[i]Ein Stein.[/i]\\n\\nLege eine \uf460- oder \uf461-Probe (2) ab.",
                   "Lege eine Weisheit- oder Geist-Probe (2) ab."),
        }
        for code, (raw, instruction) in cases.items():
            self.assertEqual(message_segments(raw, code)[-1], Segment("instruction", instruction), code)

    def test_counted_tokens(self):
        segs = message_segments("Each hero suffers 2 \uf468, \uf461 negates.", "en")
        self.assertEqual(segs, [Segment("instruction", "Each hero suffers 2 fear, Spirit negates.")])

    def test_hungarian_is_unchanged(self):
        self.assertEqual(message_segments("Szenvedj el 1 \uf468-t.")[-1].text, "Szenvedj el 1 félelmet.")


if __name__ == "__main__":
    unittest.main()
