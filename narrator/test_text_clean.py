"""Tests with real texts from the Hungarian localization."""

import unittest

from text_clean import Segment, as_narration, choice_text, clean, message_segments, split_dialogue, strip_speech_tag

N, S, I = "narration", "speech", "instruction"


class DialogueTest(unittest.TestCase):
    def test_farmer(self):
        raw = ("[i]Amikor közelebb érsz, a férfi feléd fordul, és megemeli a kalapját. - Bocsásson meg, kérem, - szólal meg. "
               "- Az én nevem Dugan. Valami összetörte a kerítésemet, és az állataim szétszéledtek. "
               "Megtenné, hogy megkeresi őket? Hálás volnék.[/i]")
        self.assertEqual(message_segments(raw), [
            Segment(N, "Amikor közelebb érsz, a férfi feléd fordul, és megemeli a kalapját."),
            Segment(S, "Bocsásson meg, kérem."),
            Segment(N, "szólal meg."),
            Segment(S, "Az én nevem Dugan. Valami összetörte a kerítésemet, és az állataim szétszéledtek. "
                       "Megtenné, hogy megkeresi őket? Hálás volnék."),
        ])

    def test_speech_first_then_instruction(self):
        raw = ("[i]- Jobban érzem magam, tudván, hogy egy olyan nemes lélek segít nekem, mint jómagad. "
               "- A farmer keze meleg és kemény, amikor a markodba csap.[/i]\\n\\nKapsz 1 lelkesedést.")
        self.assertEqual(message_segments(raw), [
            Segment(S, "Jobban érzem magam, tudván, hogy egy olyan nemes lélek segít nekem, mint jómagad."),
            Segment(N, "A farmer keze meleg és kemény, amikor a markodba csap."),
            Segment(I, "Kapsz 1 lelkesedést."),
        ])

    def test_parenthetical_dash_is_not_dialogue(self):
        segs = split_dialogue("Feltűnik, hogy az öltözékük a brí-beliekét utánozza, ám a kiejtésük másféle - "
                              "ez itt nem helybéliek afféle gyülekezete.")
        self.assertEqual([s.kind for s in segs], [N])
        self.assertIn("másféle, ez itt", segs[0].text)

    def test_attribution_without_comma(self):
        segs = split_dialogue("Ahogy megfogod a Sarj kezét, karomszerű ujjai csuklód köré fonódnak. - Bolond, - sziszegi "
                              "- Arnor holtjai ismét felemelkednek! - És ezzel húzni kezd a sikoltó szellemek fala felé.")
        self.assertEqual([s.kind for s in segs], [N, S, N, S, N])
        self.assertEqual(segs[3].text, "Arnor holtjai ismét felemelkednek!")

    def test_period_before_attribution(self):
        segs = split_dialogue("A csapat készen áll. - Egyértelmű volt, hogy előbb-utóbb valaki ránk talál. "
                              "- mormolja a nő, kardját előhúzva. Ahogyan sejtetted, ezek itt a keresett tolvajok.")
        self.assertEqual([s.kind for s in segs], [N, S, N])
        self.assertTrue(segs[2].text.startswith("mormolja a nő"))

    def test_quotes(self):
        segs = split_dialogue('A szellemek susogása sikollyá változik. "Az ügyed elveszett!" "A társaid elárulnak." Hazugság.')
        self.assertEqual([s.kind for s in segs], [N, S, N])

    def test_dialogue_outside_italics(self):
        segs = message_segments(" - Gulgotar a Néma Jogart keresi mestere, Atarin számára, - veti oda. "
                                "- Aki megtalálja, dupla adagot kap egy hétig.\\n\\nKapsz 1 ismeretet.")
        self.assertEqual([s.kind for s in segs], [S, N, S, I])

    def test_parenthetical_dash_in_rules(self):
        segs = message_segments("A 202A és 300B lapkák - a város két fele - Suhatagot jelképezik.")
        self.assertEqual(segs, [Segment(I, "A 202A és 300B lapkák, a város két fele, Suhatagot jelképezik.")])

    def test_broken_tag_uppercase(self):
        segs = message_segments("[iA lánc elpattan és lehull a földre.[/i]")
        self.assertEqual(segs, [Segment(N, "A lánc elpattan és lehull a földre.")])

    def test_paragraph_ends_speech(self):
        raw = ("[i]Nyomban ellenségessé válik. - Rohannak sok mindent jóvá kell tennie.\\n\\n"
               "Meg kell győznöd a férfit arról, hogy nem akarsz rosszat neki.[/i]")
        self.assertEqual([s.kind for s in message_segments(raw)], [N, S, N])

    def test_scare_quotes_stay_inline(self):
        segs = split_dialogue('Tovább olvasva rájössz, hogy ezek a "fenevadak" vargok.')
        self.assertEqual(segs, [Segment(N, "Tovább olvasva rájössz, hogy ezek a fenevadak vargok.")])

    def test_broken_tag(self):
        segs = message_segments("[i- Már megint? - sóhajt Grima. - Az igazat megvallva, csodálkozom.[/i]")
        self.assertEqual([s.kind for s in segs], [S, N, S])
        self.assertEqual(segs[0].text, "Már megint?")


class GlyphTest(unittest.TestCase):
    def test_damage_and_fear(self):
        self.assertEqual(clean("Elszenvedsz 1 \uf468-t. Ezután fordíts képpel felfelé 2 \uf469-t."),
                         "Elszenvedsz 1 félelmet. Ezután fordíts képpel felfelé 2 sebzést.")

    def test_test_value(self):
        self.assertEqual(clean("Végrehajthatsz egy \uf460; 2 próbát, hogy ellátsd a sebeit."),
                         "Végrehajthatsz egy Bölcsesség 2 próbát, hogy ellátsd a sebeit.")
        self.assertEqual(clean("\uf472 vagy \uf461; 3 próba."), "Észjárás vagy Lélek 3 próba.")

    def test_fate_to_success(self):
        self.assertEqual(clean("átalakíthatsz 1 \uf474-et 1 \uf46b-ré."), "átalakíthatsz 1 sorsjelet 1 sikerré.")

    def test_variable_test_value_is_dropped(self):
        self.assertEqual(clean("\uf463; {0} próba."), "Erő próba.")

    def test_end_punctuation(self):
        segs = message_segments("Helyezz le 2 haramiát a jelzett helyre.\u200b\\n(Taktika szükséges hozzá.)")
        self.assertEqual([s.text for s in segs], ["Helyezz le 2 haramiát a jelzett helyre.", "(Taktika szükséges hozzá.)"])

    def test_choice(self):
        self.assertEqual(choice_text(" - Legyetek üdvözölve, barátaim!"), "Legyetek üdvözölve, barátaim!")
        self.assertEqual(choice_text("\uf475 Odaadod a gyűrűt."), "Odaadod a gyűrűt.")
        self.assertEqual(choice_text("\uf475 - Mesélj a farkasokról"), "Mesélj a farkasokról.")


class CutsceneTest(unittest.TestCase):
    def test_untagged_letter_stays_narration(self):
        raw = ("Az árnyak egyre mélyülnek, ám senki sem veszi észre.\n\n"
               "Az utóbbi hónapokban betöréssorozat söpört végig Eriadoron.")
        self.assertTrue(all(s.kind == I for s in message_segments(raw)))
        self.assertEqual(as_narration(raw), [
            Segment(N, "Az árnyak egyre mélyülnek, ám senki sem veszi észre."),
            Segment(N, "Az utóbbi hónapokban betöréssorozat söpört végig Eriadoron."),
        ])


class SpeechTagTest(unittest.TestCase):
    def test_bare_tag_dropped(self):
        self.assertEqual(strip_speech_tag("szólal meg."), "")
        self.assertEqual(strip_speech_tag("mondja az egyik törp."), "")
        self.assertEqual(strip_speech_tag("kérdezi Onar. Aztán int."), "Aztán int.")

    def test_tag_with_action_kept(self):
        for text in ["kiáltja, és dühödten megindul feléd.",
                     "mondja Meldrum, a patikus, aki csak nemrég tért magához.",
                     "kiált le a bástyáról Bain király, ahonnan nyílvesszőt küld az ellenségre.",
                     "teszi fel a kérdést a lovag, miközben meglazítja a kardot a hüvelyben.",
                     "a király szónál köp egyet.",
                     "fordul feléd Merenil.",
                     "mosolyog a szónok.",
                     "mondja Galatir őszinte csodálattal.",
                     "szólal meg felétek fordulva.",
                     "mondja a lány halkan.",
                     "Merenil bólint."]:
            self.assertEqual(strip_speech_tag(text), text)


if __name__ == "__main__":
    unittest.main()
