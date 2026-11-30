"""Campaign prologue arrives as ui_text, not as a message popup."""

import time
import types
import unittest

from jime_narrator import Narrator
from text_clean import Segment


class _Player:
    def __init__(self):
        self.said = []
        self.stopped = 0

    def say(self, items, raw=False, lang=None):
        self.said.append(items)

    def stop(self):
        self.stopped += 1


class _Voices:
    def plan(self, segments, lang="hu"):
        return list(segments)


LETTER = ("Az árnyak egyre mélyülnek, ám senki sem veszi észre.\n\n"
          "Az utóbbi hónapokban betöréssorozat söpört végig Eriadoron.")


class CutsceneEventTest(unittest.TestCase):
    def setUp(self):
        self.player = _Player()
        self.narrator = Narrator(self.player, _Voices(), None)

    def test_menu_labels_stay_silent(self):
        self.narrator.on_event({"type": "ui_text", "label": "Label_Quit", "text": "Kilépés"})
        self.narrator.on_event({"type": "ui_text", "label": "Label_Description", "text": "Hajdan ősi királyságok."})
        self.assertEqual(self.player.said, [])

    def test_prologue_is_read_with_its_title(self):
        self.narrator.on_event({"type": "ui_text", "label": "Cutscene_Title", "text": "Arnor csontjai"})
        self.narrator.on_event({"type": "ui_text", "label": "Cutscene_Text", "text": LETTER})
        self.assertEqual(self.player.said, [[
            Segment("narration", "Arnor csontjai."),
            Segment("narration", "Az árnyak egyre mélyülnek, ám senki sem veszi észre."),
            Segment("narration", "Az utóbbi hónapokban betöréssorozat söpört végig Eriadoron."),
        ]])

    def test_adventure_card_is_read_with_the_letter_that_follows(self):
        events = [
            ("Label_ChapterTitle", "CHAPTER_NUM"),
            ("Label_AdventureTitle", "Egy árny Eriadorban"),
            ("Label_AdventureName", "Egy árny Eriadorban"),
            ("Label_Location", "A Déli-dombság"),
            ("Label_ChapterTitle", "Első fejezet"),
            ("Label_Epilogue", "[i]A Mathom-ház kirablásáról beszélnek egész Megye-szerte."),
            ("Cutscene_Title", "Arnor csontjai"),
            ("Cutscene_Text", LETTER),
        ]
        for label, text in events:
            self.narrator.on_event({"type": "ui_text", "label": label, "text": text})
        self.assertEqual(self.player.said, [])
        self.narrator.intro_deadline = time.monotonic() - 1
        self.narrator.tick()
        self.assertEqual(self.player.said, [[
            Segment("narration", "Első fejezet."),
            Segment("narration", "Egy árny Eriadorban."),
            Segment("narration", "A Déli-dombság."),
            Segment("narration", "A Mathom-ház kirablásáról beszélnek egész Megye-szerte."),
            Segment("narration", "Arnor csontjai."),
            Segment("narration", "Az árnyak egyre mélyülnek, ám senki sem veszi észre."),
            Segment("narration", "Az utóbbi hónapokban betöréssorozat söpört végig Eriadoron."),
        ]])

    def test_repeat_of_the_same_letter_is_skipped(self):
        event = {"type": "ui_text", "label": "Cutscene_Text", "text": LETTER}
        self.narrator.on_event({"type": "ui_text", "label": "Cutscene_Title", "text": "Arnor csontjai"})
        self.narrator.on_event(event)
        self.narrator.on_event({"type": "ui_text", "label": "Cutscene_Title", "text": "Arnor csontjai"})
        self.narrator.on_event(event)
        self.assertEqual(len(self.player.said), 1)


class TilePlacementTest(unittest.TestCase):
    def popup(self, text, map_window):
        player = _Player()
        narrator = Narrator(player, _Voices(), types.SimpleNamespace(map_window=map_window))
        narrator.on_event({"type": "message", "label": "Label_Message", "text": text})
        narrator.flush()
        return player.said

    def test_plain_placement_is_silent_with_the_map_window(self):
        self.assertEqual(self.popup("Helyezd le a 101A lapkát a jelzett módon.", True), [])

    def test_plain_placement_is_read_without_the_map_window(self):
        self.assertEqual(self.popup("Helyezd le a 101A lapkát a jelzett módon.", False),
                         [[Segment("instruction", "Helyezd le a 101A lapkát a jelzett módon.")]])

    def test_explore_tokens_are_silent_with_the_map_window(self):
        self.assertEqual(self.popup("Helyezz le felfedezésjelzőket.", True), [])

    def test_journey_continues_is_silent_with_the_map_window(self):
        self.assertEqual(self.popup("Az utazásod folytatódik...", True), [])

    def test_enemy_placement_is_still_read(self):
        self.assertEqual(self.popup("Helyezd a jelzett mezőre: 1 haramia.", True),
                         [[Segment("instruction", "Helyezd a jelzett mezőre: 1 haramia.")]])

    def test_story_before_the_placement_is_still_read(self):
        said = self.popup("[i]Egy ösvény kanyarog a dombok között.[/i]\\n\\nHelyezd le a 203B lapkát a jelzett módon.", True)
        self.assertEqual(said, [[Segment("narration", "Egy ösvény kanyarog a dombok között.")]])


if __name__ == "__main__":
    unittest.main()
