"""3D adapter tests with real tile events (events_20261122_170743.jsonl, tiles 400A and 209B)."""

import copy
import json
import math
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from map_export import LayoutBuilder, validate_layout, write_layout
from map_view import EXPLORE_SIZE, HEX_R, MapState, uv_affine

T209B = {"seq": 195, "type": "tile", "code": "209B", "id": 151612, "pos": [19.9295, 12.9414], "rot": 240,
         "visible": False, "explored": True,
         "hexes": [[0, 0], [1.7648, 0], [0.8824, 1.5284], [0.8824, 4.5852], [2.6472, 1.5284], [1.7648, 3.0568],
                   [2.6472, 4.5852], [-0.8824, 1.5284]],
         "art": {"texture": "Tile209B", "uv_points": [[0.8824, 3.5663, 0.5856, 0.5022], [0.8824, 5.6041, 0.7894, 0.5022],
                                                      [1.7648, 5.0947, 0.7385, 0.4139], [0, 4.0757, 0.6366, 0.5904]]}}
T400A = {"seq": 196, "type": "tile", "code": "400A", "id": 152668, "pos": [14.6351, 15.9981], "rot": 120,
         "visible": False, "explored": True,
         "hexes": [[0, 0], [-1.7648, -3.0568], [-3.5296, -3.0568], [-4.412, -1.5284], [-2.6472, -1.5284],
                   [-3.5296, 0], [-3.5296, 3.0568], [-1.7648, 0], [-7.0592, 0], [-4.412, 1.5284], [-2.6472, 1.5284],
                   [-0.8824, 1.5284], [-0.8824, -1.5284], [-7.9416, 1.5284], [-6.1768, 1.5284], [-5.2944, 0]],
         "art": {"texture": "Tile400A", "uv_points": [[-0.8824, -0.5095, 0.6608, 0.3276], [0.8824, 0.5095, 0.8646, 0.3276],
                                                      [0.8824, -0.5095, 0.8136, 0.2394], [-0.8824, 0.5095, 0.7118, 0.4159]]},
         "spaces": [{"name": "400A_Space_0", "pos": [14.6351, 15.9981]}, {"name": "400A_Space_1", "pos": [17.2823, 11.413]},
                    {"name": "400A_Space_2", "pos": [18.1648, 15.9981]}, {"name": "400A_Space_3", "pos": [13.7526, 11.413]}]}


def shown(ev, seq):
    """The bridge sends the geometry once; later state changes come without it."""
    return {"seq": seq, "type": "tile", "code": ev["code"], "id": ev["id"], "pos": ev["pos"], "rot": ev["rot"],
            "visible": True, "explored": True}


def build(*events):
    b = LayoutBuilder()
    for ev in events:
        b.on_event(copy.deepcopy(ev))
    return b


def world_hexes(entry):
    a = math.radians(entry["rotation_deg"])
    c, s = math.cos(a), math.sin(a)
    return [(entry["x"] + c * x - s * y, entry["y"] + s * x + c * y) for x, y in entry["hexes"]]


class LayoutTest(unittest.TestCase):
    def test_values_are_copied_exactly(self):
        lay = build(T400A, shown(T400A, 300)).layout()
        t = lay["tiles"][0]
        self.assertEqual((t["code"], t["id"], t["x"], t["y"], t["rotation_deg"]), ("400A", 152668, 14.6351, 15.9981, 120))
        self.assertEqual(t["hexes"], T400A["hexes"])
        self.assertTrue(t["visible"])
        self.assertEqual(validate_layout(lay), [])

    def test_world_hexes_match_2d_map(self):
        lay = build(T400A, shown(T400A, 300)).layout()
        st = MapState()
        st.on_event(copy.deepcopy(T400A))
        expected, _ = MapState.hex_centres(st.tiles[152668])
        for (x, y), (ex, ey) in zip(world_hexes(lay["tiles"][0]), expected):
            self.assertAlmostEqual(x, ex, places=9)
            self.assertAlmostEqual(y, ey, places=9)

    def test_uv_mapping_reproduces_bridge_points(self):
        t = build(T400A).layout()["tiles"][0]
        self.assertEqual(t["uv"]["source"], "bridge")
        a, off = t["uv"]["a"], t["uv"]["t"]
        for x, y, u, v in T400A["art"]["uv_points"]:
            self.assertAlmostEqual(a[0][0] * u + a[0][1] * v + off[0], x, places=3)
            self.assertAlmostEqual(a[1][0] * u + a[1][1] * v + off[1], y, places=3)
        ref_a, ref_t = uv_affine(T400A["art"]["uv_points"])
        self.assertAlmostEqual(a[0][0], ref_a[0][0], places=12)
        self.assertAlmostEqual(off[1], ref_t[1], places=12)

    def test_spaces_are_tile_local_hex_centres(self):
        t = build(T400A).layout()["tiles"][0]
        self.assertEqual(len(t["spaces"]), 4)
        for p in t["spaces"]:
            self.assertIn(p, T400A["hexes"])
        back = world_hexes({**t, "hexes": t["spaces"]})
        for (x, y), s in zip(back, T400A["spaces"]):
            self.assertAlmostEqual(x, s["pos"][0], places=3)
            self.assertAlmostEqual(y, s["pos"][1], places=3)

    def test_spaces_missing_is_empty_list(self):
        self.assertEqual(build(T209B).layout()["tiles"][0]["spaces"], [])

    def test_order_follows_reveal_not_event_order(self):
        b = build(T209B, T400A, shown(T400A, 300), shown(T209B, 400))
        self.assertEqual([t["code"] for t in b.layout()["tiles"]], ["400A", "209B"])
        self.assertEqual([t["order"] for t in b.layout()["tiles"]], [0, 1])

    def test_unrevealed_tiles_are_kept_but_invisible(self):
        lay = build(T209B, T400A, shown(T400A, 300)).layout()
        self.assertEqual([(t["code"], t["visible"]) for t in lay["tiles"]], [("400A", True), ("209B", False)])

    def test_limit_and_only(self):
        b = build(T209B, T400A, shown(T400A, 300), shown(T209B, 400))
        self.assertEqual([t["code"] for t in b.layout(limit=1)["tiles"]], ["400A"])
        self.assertEqual([t["code"] for t in b.layout(only={"209B"})["tiles"]], ["209B"])

    def test_existing_tile_entry_unchanged_when_second_appears(self):
        b = build(T209B, T400A, shown(T400A, 300))
        first = b.layout()["tiles"][0]
        b.on_event(shown(T209B, 400))
        self.assertEqual(b.layout()["tiles"][0], first)

    def test_reset_clears_layout(self):
        b = build(T400A, shown(T400A, 300), {"type": "map_reset"})
        self.assertEqual(b.layout()["tiles"], [])

    def test_tiles_share_an_edge(self):
        """400A and 209B are neighbours in this game: some hex centres are exactly one hex step apart."""
        lay = build(T209B, T400A, shown(T400A, 300), shown(T209B, 400)).layout()
        h400, h209 = (world_hexes(t) for t in lay["tiles"])
        dists = [math.dist(p, q) for p in h400 for q in h209]
        self.assertAlmostEqual(min(dists), 1.7648, places=3)
        self.assertGreater(min(dists), 1.7)


BANDIT_FORT = {"type": "adventure_start", "adventure": "2_Bandit Fort",
               "model": {"_name": "2_Bandit Fort", "Type": "Battleboard", "RestAreaType": "Forest"}}


def terrain(tid, name, kind, pos, rot=None, visible=True):
    ev = {"type": "token", "id": tid, "name": name, "node_type": "Terrain", "token_type": kind, "pos": pos,
          "visible": visible}
    if rot is not None:
        ev["rot"] = rot
    return ev


class BattleLayoutTest(unittest.TestCase):
    """Real Bandit Fort tokens (events_20261129_132308.jsonl, seq 411-421)."""

    def test_journey_has_no_battle(self):
        self.assertNotIn("battle", build(T400A).layout())

    def test_boards_and_terrain(self):
        with mock.patch("map_view.terrain_rotation", return_value=None):
            lay = build(BANDIT_FORT, terrain(-26454, "Terrain_Bush", "Terrain_Bushes", [-0.04, 3.42]),
                        {"type": "token", "id": 1, "token_type": "Circle_Search", "pos": [1, 1], "visible": True},
                        terrain(-26542, "Terrain_Wall", "Terrain_Wall", [5.01, -3.24], visible=False)).layout()
        b = lay["battle"]
        self.assertEqual(b["scene"], "forest")
        self.assertEqual([(x["x"], x["y"], x["visible"]) for x in b["boards"]], [(0.0, 0.0, True), (10.0, 0.0, True)])
        self.assertEqual([(t["kind"], t["x"], t["y"], t["visible"]) for t in b["terrain"]],
                         [("Terrain_Bushes", -0.04, 3.42, True), ("Terrain_Wall", 5.01, -3.24, False)])
        self.assertEqual(validate_layout(lay), [])

    def test_other_tokens_go_to_the_3d_view(self):
        lay = build(BANDIT_FORT, {"type": "token", "id": 1, "token_type": "Circle_Threat", "pos": [14.53, 4.15],
                                  "visible": True}).layout()
        tok, = lay["battle"]["tokens"]
        self.assertNotIn("map_tokens", lay)
        self.assertEqual((tok["kind"], tok["x"], tok["y"], tok["square"]), ("Circle_Threat", 14.53, 4.15, False))
        self.assertAlmostEqual(tok["size"], HEX_R * 1.15)
        self.assertAlmostEqual(tok["face_v"], 119 / 128)
        self.assertEqual(validate_layout(lay), [])

    def test_rotation_from_bridge_else_from_prefab(self):
        prefab = {"2_Bandit Fort": {"Terrain_Wall (1)": 90.0, "Terrain_Wall (2)": 0.0}}
        with mock.patch("map_view.terrain_rotation", side_effect=lambda adv, name: prefab.get(adv, {}).get(name)):
            lay = build(BANDIT_FORT, terrain(-26564, "Terrain_Wall (1)", "Terrain_Wall", [6.49, -1.77]),
                        terrain(-26586, "Terrain_Wall (2)", "Terrain_Wall", [5.04, 3.27], rot=45.0)).layout()
        self.assertEqual({t["name"]: t["rotation_deg"] for t in lay["battle"]["terrain"]},
                         {"Terrain_Wall (1)": 90.0, "Terrain_Wall (2)": 45.0})

    def test_bridge_scene_name_wins_over_rest_area(self):
        b = build(BANDIT_FORT, {"type": "battleboard", "skins": ["Quarry", "Town"], "visibility": [True, False],
                                "boards": [{"name": "Board1", "scene": "BattleBoard_Rock"}]})
        battle = b.layout()["battle"]
        self.assertEqual(battle["scene"], "rock")
        self.assertEqual([(x["skin"], x["visible"]) for x in battle["boards"]], [("Quarry", True), ("Town", False)])

    def test_bad_terrain_is_reported(self):
        lay = build(BANDIT_FORT, terrain(5, "Terrain_Bush", "Terrain_Bushes", [0, 0])).layout()
        lay["battle"]["terrain"][0]["rotation_deg"] = None
        self.assertTrue(any("battle.terrain" in e for e in validate_layout(lay)))


class MapTokensTest(unittest.TestCase):
    @staticmethod
    def token(tid, pos, kind="Circle_Search", visible=True):
        return {"type": "token", "id": tid, "token_type": kind, "pos": pos, "visible": visible}

    def test_only_visible_tokens_with_a_position_are_exported(self):
        lay = build(T400A, shown(T400A, 300),
                    self.token(1, T400A["pos"], "Circle_Explore"),
                    self.token(2, T400A["pos"], visible=False), self.token(3, None)).layout()
        token, = lay["map_tokens"]
        self.assertEqual((token["id"], token["x"], token["y"]), (1, *T400A["pos"]))
        self.assertTrue(token["square"])
        self.assertEqual(token["size"], EXPLORE_SIZE)
        self.assertAlmostEqual(token["rotation_deg"], 150.0, places=1)
        self.assertEqual(validate_layout(lay), [])

    def test_move_hide_and_reset_update_the_export(self):
        b = build(T400A, shown(T400A, 300), self.token(1, T400A["pos"]))
        b.on_event(self.token(1, [12, 12]))
        self.assertEqual(b.layout()["map_tokens"][0]["x"], 12)
        b.on_event(self.token(1, [12, 12], visible=False))
        self.assertEqual(b.layout()["map_tokens"], [])
        b.on_event(self.token(1, [12, 12]))
        b.on_event({"type": "map_reset"})
        self.assertEqual(b.layout()["map_tokens"], [])

    def test_partial_replay_keeps_only_tokens_on_included_tiles(self):
        b = build(T209B, T400A, shown(T400A, 300), shown(T209B, 400),
                  self.token(1, T400A["pos"]), self.token(2, T209B["pos"]))
        self.assertEqual([t["id"] for t in b.layout(limit=1)["map_tokens"]], [1])
        self.assertEqual([t["id"] for t in b.layout(only={"209B"})["map_tokens"]], [2])

    def test_map_tokens_are_optional_but_validated_when_present(self):
        lay = build(T400A, shown(T400A, 300), self.token(1, T400A["pos"])).layout()
        old = {k: v for k, v in lay.items() if k != "map_tokens"}
        self.assertEqual(validate_layout(old), [])
        lay["map_tokens"][0]["size"] = -1
        self.assertIn("map_tokens[0]: érvénytelen jelző", validate_layout(lay))


class ValidateTest(unittest.TestCase):
    def good(self):
        return build(T400A, shown(T400A, 300)).layout()

    def test_bad_values(self):
        lay = self.good()
        lay["tiles"][0]["rotation_deg"] = float("nan")
        lay["tiles"][0]["x"] = None
        lay["tiles"][0]["spaces"] = [[1.0]]
        errors = validate_layout(lay)
        self.assertTrue(any("spaces" in e for e in errors))
        self.assertTrue(any("rotation_deg" in e for e in errors))
        self.assertTrue(any(" x" in e for e in errors))

    def test_missing_code_and_degenerate_uv(self):
        lay = self.good()
        lay["tiles"][0]["code"] = ""
        lay["tiles"][0]["uv"]["a"] = [[0, 0], [0, 0]]
        errors = validate_layout(lay)
        self.assertTrue(any("lapazonosító" in e for e in errors))
        self.assertTrue(any("uv" in e for e in errors))

    def test_version(self):
        lay = self.good()
        lay["version"] = 2
        self.assertTrue(validate_layout(lay))

    def test_write_is_atomic_and_skips_unchanged(self):
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / "sub" / "layout.json"
            lay = self.good()
            self.assertTrue(write_layout(lay, out))
            self.assertFalse(write_layout(lay, out))
            self.assertEqual(json.loads(out.read_text(encoding="utf-8"))["tiles"][0]["code"], "400A")
            self.assertFalse(out.with_suffix(".tmp").exists())


if __name__ == "__main__":
    unittest.main()
