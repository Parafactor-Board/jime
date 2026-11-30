import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from jime_collector import Tailer, build_state, connect

EVENTS = [
    {"type": "session_start", "session": "20261122_101200", "game_version": "1.6.6"},
    {"type": "game_reset"},
    {"type": "tile", "code": "302A", "id": 101, "pos": [18.264, -7.41], "rot": 300, "local_rotations": 3,
     "section": "Section_0", "visible": False, "explored": False,
     "spaces": [{"name": "302A_Space_0", "pos": [18.26, -7.41]}, {"name": "302A_Space_1", "pos": [17.38, -2.82]}]},
    {"type": "tile", "code": "400A", "id": 102, "pos": [29.736, 0.232], "rot": 0, "local_rotations": 0,
     "section": "Section_2", "visible": False, "explored": False, "spaces": []},
    {"type": "adventure_start", "adventure": "Adventure_Thieves", "model": {"_name": "Thieves"}, "threat_max": 64},
    {"type": "phase", "phase": "HeroPhase"},
    {"type": "tile", "code": "302A", "id": 101, "pos": [18.264, -7.41], "rot": 300, "local_rotations": 3,
     "section": "Section_0", "visible": True, "explored": False},
    {"type": "message", "label": "Label_Message", "path": "UI Root/MessagePopup/Label_Message",
     "text": "Helyezd le a 302A lapkát a jelzett módon."},
    {"type": "tile", "code": "302A", "id": 101, "pos": [18.264, -7.41], "rot": 300, "local_rotations": 3,
     "section": "Section_0", "visible": True, "explored": True},
    {"type": "token", "id": 501, "name": "130_Farmer Dugan(Clone)", "node_type": "Encounter",
     "token_type": "Circle_Dwarf", "encounter_id": 130, "terrain_id": -1, "space": "302A_Space_1",
     "tile": "302A", "pos": [19.493, -3.061], "visible": True},
    {"type": "token_click", "id": 501},
    {"type": "objective", "label": "Label_Objective", "path": "x/Label_Objective", "text": " Győzzétek le a haramiákat."},
    {"type": "enemy", "id": 900, "key": "SpawnedGroup_2_Ruffian", "model": "2_Ruffian", "name": "haramia",
     "health": [5, 5, 0], "units_remaining": 2, "exhausted": False, "space": None, "tile": None, "pos": None,
     "status": "active"},
    {"type": "enemy_roster", "ids": [900]},
    {"type": "threat", "value": 10, "max": 64},
    {"type": "enemy", "id": 900, "key": "SpawnedGroup_2_Ruffian", "model": "2_Ruffian", "name": "haramia",
     "health": [5, 0, 0], "units_remaining": 1, "exhausted": False, "space": "209A_Space_1", "tile": "209A",
     "pos": [9.44, 4.82], "status": "active"},
    {"type": "token", "id": 501, "name": "130_Farmer Dugan(Clone)", "node_type": "Encounter",
     "token_type": "Circle_Dwarf", "encounter_id": 130, "terrain_id": -1, "space": "302A_Space_1",
     "tile": "302A", "pos": [19.493, -3.061], "visible": False},
    {"type": "phase", "phase": "ShadowPhase"},
    {"type": "phase", "phase": "HeroPhase"},
    {"type": "enemy_roster", "ids": []},
]


def write_events(directory, name, events, start_seq=1, partial_tail=None):
    path = Path(directory) / name
    with open(path, "a", encoding="utf-8") as fh:
        for i, ev in enumerate(events):
            line = {"seq": start_seq + i, "ts": f"2026-11-22T10:16:{i:02d}.000", "frame": i, **ev}
            fh.write(json.dumps(line, ensure_ascii=False) + "\n")
        if partial_tail:
            fh.write(partial_tail)
    return path


class CollectorTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.events_dir = Path(self.tmp.name) / "events"
        self.events_dir.mkdir()
        self.db = str(Path(self.tmp.name) / "test.db")

    def tearDown(self):
        self.tmp.cleanup()

    def test_full_flow(self):
        write_events(self.events_dir, "events_20261122_101200.jsonl", EVENTS)
        tailer = Tailer(self.db, self.events_dir)
        self.assertEqual(tailer.poll(), len(EVENTS))
        tailer.con.close()

        con = connect(self.db)
        st = build_state(con)
        self.assertEqual(st["adventure"], "Adventure_Thieves")
        self.assertEqual(st["round"], 2)
        self.assertEqual(st["phase"], "HeroPhase")
        self.assertEqual(st["threat"], 10)
        self.assertEqual(st["threat_max"], 64)
        self.assertEqual(st["objective"], "Győzzétek le a haramiákat.")

        tiles = {t["code"]: t for t in st["tiles"]}
        self.assertEqual(set(tiles), {"302A", "400A"})
        self.assertEqual(tiles["302A"]["visible"], 1)
        self.assertEqual(tiles["302A"]["explored"], 1)
        self.assertIsNotNone(tiles["302A"]["revealed_at"])
        self.assertEqual(len(tiles["302A"]["spaces"]), 2)
        self.assertEqual(tiles["400A"]["visible"], 0)

        self.assertEqual(st["tokens"], [])
        token = dict(con.execute("SELECT * FROM tokens WHERE token_id=501").fetchone())
        self.assertEqual(token["clicks"], 1)
        self.assertEqual(token["visible"], 0)
        self.assertIsNotNone(token["hidden_at"])

        self.assertEqual(st["enemies"], [])
        enemy = dict(con.execute("SELECT * FROM enemies WHERE enemy_id=900").fetchone())
        self.assertEqual(enemy["status"], "removed")
        self.assertEqual(enemy["tile"], "209A")
        self.assertEqual(json.loads(enemy["health_json"]), [5, 0, 0])

        kinds = [m["kind"] for m in st["messages"]]
        self.assertEqual(kinds, ["message", "objective"])
        self.assertEqual(con.execute("SELECT COUNT(*) FROM events").fetchone()[0], len(EVENTS))
        con.close()

    def test_incremental_tail_and_partial_line(self):
        first, rest = EVENTS[:5], EVENTS[5:]
        path = write_events(self.events_dir, "events_20261122_101200.jsonl", first, partial_tail='{"seq": 99, "ty')
        tailer = Tailer(self.db, self.events_dir)
        self.assertEqual(tailer.poll(), len(first))
        self.assertEqual(tailer.poll(), 0)

        content = path.read_text(encoding="utf-8")
        path.write_text(content[: content.rindex("\n") + 1], encoding="utf-8")
        write_events(self.events_dir, path.name, rest, start_seq=len(first) + 1)
        self.assertEqual(tailer.poll(), len(rest))
        self.assertEqual(tailer.con.execute("SELECT COUNT(*) FROM events").fetchone()[0], len(EVENTS))
        tailer.con.close()

    def test_new_map_after_reset(self):
        write_events(self.events_dir, "events_20261122_101200.jsonl", EVENTS + [
            {"type": "game_reset"},
            {"type": "tile", "code": "101A", "id": 201, "pos": [1, 2], "rot": 0, "local_rotations": 0,
             "section": "Section_0", "visible": False, "explored": False, "spaces": []},
        ])
        tailer = Tailer(self.db, self.events_dir)
        tailer.poll()
        maps = tailer.con.execute("SELECT COUNT(*) FROM maps").fetchone()[0]
        self.assertEqual(maps, 2)
        st = build_state(tailer.con)
        self.assertEqual([t["code"] for t in st["tiles"]], ["101A"])
        self.assertEqual(st["round"], 0)
        tailer.con.close()


if __name__ == "__main__":
    unittest.main()
