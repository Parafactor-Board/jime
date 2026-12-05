"""2D map camera: the frame covers the whole adventure board, so revealing a tile does not move it."""

import math
import sys
import unittest
from unittest import mock

import screens
from map_view import (CLOUD_DISSIPATE_S, MapState, choose_rotation, fill_white_corners, parse_geometry, round_corners,
                      round_token)


def tile(tid, code, pos, visible):
    return {"type": "tile", "id": tid, "code": code, "pos": pos, "rot": 0, "visible": visible, "explored": False,
            "hexes": [[0, 0], [1.7648, 0]]}


def bounds(points):
    pts = list(points)
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    return min(xs), min(ys), max(xs), max(ys)


class BoardFrameTest(unittest.TestCase):
    def test_hidden_tiles_are_part_of_the_frame_from_the_start(self):
        st = MapState()
        st.on_event(tile(1, "302A", [9.6977, 2.8432], False))
        st.on_event(tile(2, "301A", [14.9922, -12.4406], False))
        st.on_event(tile(3, "209A", [25.5811, 8.9566], False))
        before = bounds(st.board_points())
        st.on_event(tile(1, "302A", [9.6977, 2.8432], True))
        self.assertEqual(bounds(st.board_points()), before)
        self.assertEqual(before, (9.6977, -12.4406, 25.5811 + 1.7648, 8.9566))

    def test_old_files_without_hidden_tiles_fit_the_revealed_ones(self):
        st = MapState()
        st.on_event(tile(1, "205A", [13.8524, 3.289], True))
        st.on_event(tile(2, "208A", [19.1469, 3.289], True))
        self.assertEqual(bounds(st.board_points()), bounds(st.visible_points()))

    def test_reset_right_after_the_layout_keeps_the_adventure_tiles(self):
        st = MapState()
        old = tile(9, "205A", [13.8524, 3.289], True)
        old["ts"] = "2026-11-29T11:40:00.000"
        st.on_event(old)
        laid = tile(1, "302A", [9.6977, 2.8432], False)
        laid["ts"] = "2026-11-29T12:05:46.282"
        st.on_event(laid)
        st.on_event({"type": "game_reset", "ts": "2026-11-29T12:05:48.892"})
        self.assertEqual(set(st.tiles), {1})

    def test_new_game_forgets_the_old_board(self):
        st = MapState()
        st.on_event(tile(1, "302A", [9.6977, 2.8432], False))
        st.on_event({"type": "game_reset"})
        self.assertEqual(list(st.board_points()), [])


class BattleboardTest(unittest.TestCase):
    def start(self, st, kind="Battleboard"):
        st.on_event({"type": "game_reset"})
        st.on_event({"type": "adventure_start", "adventure": "2_Bandit Fort",
                     "model": {"_name": "2_Bandit Fort", "Type": kind}})

    def test_battle_adventure_shows_both_boards(self):
        st = MapState()
        self.start(st)
        self.assertEqual([b["centre"] for b in st.boards if b["visible"]], [(0.0, 0.0), (10.0, 0.0)])
        pts = list(st.board_points())
        self.assertEqual((min(p[0] for p in pts), max(p[0] for p in pts)), (-5.0, 15.0))

    def test_bridge_reports_skins_and_visibility(self):
        st = MapState()
        self.start(st)
        st.on_event({"type": "battleboard", "skins": ["Quarry"], "visibility": [True, False]})
        self.assertEqual([(b["skin"], b["visible"]) for b in st.boards], [("Quarry", True)])
        st.on_event({"type": "battleboard", "skins": ["Grass", "Town"], "visibility": [True, False]})
        st.on_event({"type": "board_visibility", "board": 1, "visible": True})
        self.assertEqual([(b["skin"], b["visible"]) for b in st.boards], [("Grass", True), ("Town", True)])
        st.on_event({"type": "script", "action": "SetBoardVisibility", "data": {"BoardIndex": 0, "Visible": False}})
        self.assertFalse(st.boards[0]["visible"])

    def test_journey_after_battle_has_no_boards(self):
        st = MapState()
        self.start(st)
        self.start(st, kind="Journey")
        self.assertEqual(st.boards, [])


class FogTest(unittest.TestCase):
    def test_cloud_over_hidden_tile_blows_away_after_reveal(self):
        st = MapState()
        st.on_event(tile(1, "302A", [9.6977, 2.8432], False))
        (centre, rot, rise), = st.clouds(0.0)
        self.assertEqual(rise, 0.0)
        self.assertAlmostEqual(centre[0], 9.6977 + 1.7648 / 2)
        st.on_event(tile(1, "302A", [9.6977, 2.8432], True))
        born = st.tiles[1]["born"]
        (_, rot_after, rise), = st.clouds(born + CLOUD_DISSIPATE_S / 2)
        self.assertAlmostEqual(rise, 0.5)
        self.assertEqual(rot_after, rot)
        self.assertEqual(list(st.clouds(born + CLOUD_DISSIPATE_S)), [])

    def test_no_fog_without_hidden_tiles(self):
        st = MapState()
        st.on_event(tile(1, "205A", [13.8524, 3.289], True))
        self.assertEqual(list(st.clouds(0.0)), [])


class ExploreTokenTest(unittest.TestCase):
    def test_white_corners_are_painted_with_the_rim(self):
        from PIL import Image
        img = Image.new("RGBA", (32, 32), (20, 40, 20, 255))
        for xy in [(0, 0), (1, 0), (31, 0), (0, 31), (31, 31)]:
            img.putpixel(xy, (255, 255, 255, 255))
        img.putpixel((16, 16), (255, 255, 255, 255))
        out = fill_white_corners(img)
        self.assertEqual(out.getpixel((0, 0)), (20, 40, 20, 255))
        self.assertEqual(out.getpixel((31, 31)), (20, 40, 20, 255))
        self.assertEqual(out.getpixel((16, 16)), (255, 255, 255, 255))

    def test_square_corners_are_rounded(self):
        from PIL import Image
        out = round_corners(Image.new("RGBA", (40, 40), (20, 40, 20, 255)), 8)
        self.assertEqual(out.getpixel((0, 0))[3], 0)
        self.assertEqual(out.getpixel((39, 39))[3], 0)
        self.assertEqual(out.getpixel((20, 0))[3], 255)
        self.assertEqual(out.getpixel((20, 20))[3], 255)

    def test_round_token_edge_is_cut_to_a_circle_with_a_rim(self):
        """The round textures' face runs past the left and right edge: the flat part must not show."""
        from PIL import Image
        out = round_token(Image.new("RGBA", (100, 100), (200, 60, 40, 255)))
        self.assertEqual(out.getpixel((0, 50))[3], 0)
        self.assertEqual(out.getpixel((99, 50))[3], 0)
        self.assertEqual(out.getpixel((5, 5))[3], 0)
        self.assertEqual(out.getpixel((50, 50)), (200, 60, 40, 255))
        r, g, b, a = out.getpixel((4, 50))
        self.assertGreater(a, 0)
        self.assertLess(r, 120)

    def test_terrain_rotation_from_bridge_else_prefab(self):
        st = MapState()
        st.on_event({"type": "adventure_start", "adventure": "2_Bandit Fort", "model": {"Type": "Battleboard"}})
        prefab = {"2_Bandit Fort": {"Terrain_Wall (1)": 90.0}}
        with mock.patch("map_view.terrain_rotation", side_effect=lambda adv, name: prefab.get(adv, {}).get(name)):
            self.assertEqual(st.terrain_rotation({"name": "Terrain_Wall (1)"}), 90.0)
            self.assertEqual(st.terrain_rotation({"name": "Terrain_Wall (1)", "rot": 180.0}), 180.0)
            self.assertEqual(st.terrain_rotation({"name": "Terrain_Bush"}), 0.0)

    def explore(self, st):
        st.on_event({"type": "token", "id": 7, "token_type": "Circle_Explore", "pos": [10.0, 3.0], "visible": True})
        return st.tokens[7]

    def test_angle_follows_the_tile_texture(self):
        st = MapState()
        t = tile(1, "101A", [9.6977, 2.8432], True)
        t["rot"] = 60
        a = math.radians(90)   # texture u axis 90° to the tile's local x
        t["art"] = {"uv_points": [[10 * math.cos(a) * u - 10 * math.sin(a) * v, 10 * math.sin(a) * u + 10 * math.cos(a) * v, u, v]
                                  for u, v in ((0, 0), (1, 0), (0, 1), (1, 1))]}
        st.on_event(t)
        self.assertAlmostEqual(st.token_angle(self.explore(st)), 150.0)

    def test_angle_without_uv_points_uses_the_tile_rotation(self):
        st = MapState()
        t = tile(1, "301A", [9.6977, 2.8432], True)
        t["rot"] = 240
        st.on_event(t)
        self.assertAlmostEqual(st.token_angle(self.explore(st)), 210.0)

    def test_round_tokens_stay_upright(self):
        st = MapState()
        st.on_event(tile(1, "301A", [9.6977, 2.8432], True))
        st.on_event({"type": "token", "id": 8, "token_type": "Circle_Search", "pos": [10.0, 3.0], "visible": True})
        self.assertEqual(st.token_angle(st.tokens[8]), 0.0)


class RotationTest(unittest.TestCase):
    # Bandit Hunt board in a 1024x642 window: 21.3 px/unit upright, 24.4 turned by 90°.
    scales = {0: 21.3, 90: 24.4, 180: 21.3, 270: 24.4}

    def test_auto_turns_a_portrait_board_on_a_landscape_window(self):
        self.assertEqual(choose_rotation("auto", 0, self.scales.get), 90)

    def test_auto_keeps_the_current_one_without_a_clear_gain(self):
        close = {0: 22.0, 90: 23.0}
        self.assertEqual(choose_rotation("auto", 0, close.get), 0)
        self.assertEqual(choose_rotation("auto", 90, close.get), 90)

    def test_fixed_rotation_wins(self):
        for value in ("0", "90", "180", "270"):
            self.assertEqual(choose_rotation(value, 90, self.scales.get), int(value))

    def test_bad_value_falls_back_to_upright(self):
        self.assertEqual(choose_rotation("45", 90, self.scales.get), 0)
        self.assertEqual(choose_rotation(None, 90, self.scales.get), 0)

    def test_geometry_on_a_monitor_left_of_the_primary(self):
        self.assertEqual(parse_geometry("1000x700+-1500+120"), (1000, 700, -1500, 120))
        self.assertIsNone(parse_geometry(""))


@unittest.skipUnless(sys.platform == "win32", "Windows monitor list")
class ScreensTest(unittest.TestCase):
    def test_primary_monitor_comes_first(self):
        mons = screens.monitors()
        self.assertTrue(mons)
        self.assertTrue(mons[0]["primary"])
        self.assertGreater(mons[0]["w"], 0)

    def test_unknown_device_falls_back_to_primary(self):
        self.assertTrue(screens.find("nincs ilyen")["primary"])

    def test_no_choice_leaves_the_window_where_it_is(self):
        self.assertIsNone(screens.find(""))

    def test_point_is_found_on_its_monitor(self):
        mons = [{"device": "A", "x": 0, "y": 0, "w": 2560, "h": 1440},
                {"device": "B", "x": -1440, "y": -758, "w": 1440, "h": 2560}]
        self.assertEqual(screens.containing(-700, 500, mons)["device"], "B")
        self.assertEqual(screens.containing(3692, 680, mons), None)


class TableScreenTest(unittest.TestCase):
    ENV = {"KERET_TABLE_SCREEN": '{"device": "T", "connected": true, "insets": '
                                 '{"left": 0.05, "top": 0.1, "right": 0.15, "bottom": 0}}'}

    def test_only_the_table_monitor_shrinks_unevenly(self):
        table = screens.table_screen(self.ENV)
        mon = {"device": "T", "x": 1920, "y": 0, "w": 1920, "h": 1080, "primary": False}
        self.assertEqual(screens.visible_area(mon, table), dict(mon, x=2016, y=108, w=1536, h=972))
        other = dict(mon, device="O")
        self.assertIs(screens.visible_area(other, table), other)

    def test_missing_or_broken_variable(self):
        self.assertIsNone(screens.table_screen({}))
        self.assertIsNone(screens.table_screen({"KERET_TABLE_SCREEN": "{nem json"}))
        self.assertIsNone(screens.table_screen({"KERET_TABLE_SCREEN": '{"device": "T"}'}))

    def test_no_chosen_monitor_means_the_table_screen(self):
        mons = [{"device": "P", "x": 0, "y": 0, "w": 1920, "h": 1080, "primary": True},
                {"device": "T", "x": 1920, "y": 0, "w": 1920, "h": 1080, "primary": False}]
        with mock.patch.dict("os.environ", self.ENV), mock.patch.object(screens, "monitors", return_value=mons):
            self.assertEqual(screens.find("")["device"], "T")
        with mock.patch.dict("os.environ", {}, clear=True), mock.patch.object(screens, "monitors", return_value=mons):
            self.assertIsNone(screens.find(""))


if __name__ == "__main__":
    unittest.main()
