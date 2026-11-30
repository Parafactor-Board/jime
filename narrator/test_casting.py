"""Speaker detection tests with real localization texts."""

import unittest

from casting import Casting
from text_clean import message_segments


def speakers(raw, casting=None, now=0):
    casting = casting or Casting()
    return [(sp, vt) for seg, sp, vt in casting.assign(message_segments(raw), now=now) if seg.kind == "speech"]


class CastingTest(unittest.TestCase):
    def test_attribution_after(self):
        raw = ("[i]A tárgyalások végeztével Onar morgolódik. - Hozzátok a szekeret! Tartsátok szemmel az erdőt! "
               "- kiáltja Onar, és azzal elindulnak visszafelé.[/i]")
        self.assertEqual(speakers(raw), [("Onar", "torp")])

    def test_name_before(self):
        raw = "[i]Mari a kezeit kötényébe törölgetve elmosolyodik. - Nos, kedveském, én vagyok a királyi gyógyító.[/i]"
        self.assertEqual(speakers(raw), [("Mari", "no")])

    def test_role_and_carry_within_message(self):
        raw = ("[i]Egy nő lép előre, karján és arcán furcsa tetoválások. - Eltévedtél tán? - mordul vissza. "
               "- Nem kellett volna idejönnöd.[/i]")
        self.assertEqual(speakers(raw), [("nő", "no"), ("nő", "no")])

    def test_ghost_king(self):
        raw = ("[i]- Halandó csökevény, - sziszegi a Sarj. - Visszatértél hát, hogy megízleld a halált?[/i]")
        self.assertEqual(speakers(raw), [("Sarj", "szellem"), ("Sarj", "szellem")])

    def test_carry_across_popups(self):
        c = Casting()
        speakers("[i]Galatir feléd fordul. - Üdvözöllek, vándor.[/i]", c, now=0)
        self.assertEqual(speakers("[i]- Kövess, ha mersz.[/i]", c, now=10), [("Galatir", "tunde_ferfi")])
        self.assertEqual(speakers("[i]- Ki vagy te?[/i]", c, now=200), [("?", "ferfi")])

    def test_role_refers_to_named_character(self):
        raw = ("[i]Merenillel találkozol, aki egy csapat tünde vadász társaságában éppen íjának húrját feszíti. "
               "Jöttödre a lány hangosan füttyent egyet. - Mindeddig csak kisebb csapatokkal akadtunk össze, - meséli.[/i]")
        self.assertEqual(speakers(raw), [("Merenil", "tunde_no")])

    def test_mentioned_object_is_not_speaker(self):
        raw = ("[i]Halbarad Atarin seregeiről beszél. A férfi bólint. - Amikor eljön az idő, a harcosaim melletted állnak majd.[/i]")
        self.assertEqual(speakers(raw), [("Halbarad", "ferfi")])

    def test_unknown_defaults_to_generic_male(self):
        self.assertEqual(speakers("[i]- Már megint?[/i]"), [("?", "ferfi")])


if __name__ == "__main__":
    unittest.main()
