"""JiME collector: tails JimeBridge event files into SQLite and serves live state over HTTP."""

import argparse
import json
import os
import re
import sqlite3
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

DEFAULT_EVENTS_DIR = r"C:\Program Files (x86)\Steam\steamapps\common\Journeys in Middle-earth\BepInEx\jime_events"
DEFAULT_DB = str(Path(__file__).resolve().parent.parent / "data" / "jime.db")
FILE_RE = re.compile(r"^events_(\d{8}_\d{6})\.jsonl$")
MESSAGE_KINDS = {"message", "objective", "gain"}

SCHEMA = """
CREATE TABLE IF NOT EXISTS sessions (
    id TEXT PRIMARY KEY,
    file TEXT NOT NULL,
    started TEXT,
    game_version TEXT,
    last_seq INTEGER NOT NULL DEFAULT 0,
    file_offset INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS maps (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT NOT NULL,
    started TEXT,
    adventure TEXT,
    model_json TEXT,
    threat_max INTEGER
);
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT NOT NULL,
    seq INTEGER NOT NULL,
    ts TEXT NOT NULL,
    type TEXT NOT NULL,
    map_id INTEGER,
    round INTEGER,
    phase TEXT,
    data TEXT NOT NULL,
    UNIQUE (session_id, seq)
);
CREATE INDEX IF NOT EXISTS ix_events_type ON events (type);
CREATE INDEX IF NOT EXISTS ix_events_map ON events (map_id);
CREATE TABLE IF NOT EXISTS tiles (
    map_id INTEGER NOT NULL,
    tile_id INTEGER NOT NULL,
    code TEXT NOT NULL,
    x REAL, y REAL, rot REAL,
    local_rotations INTEGER,
    section TEXT,
    visible INTEGER NOT NULL DEFAULT 0,
    explored INTEGER NOT NULL DEFAULT 0,
    spaces_json TEXT,
    first_seen TEXT,
    revealed_at TEXT,
    explored_at TEXT,
    updated_at TEXT,
    PRIMARY KEY (map_id, tile_id)
);
CREATE TABLE IF NOT EXISTS tokens (
    map_id INTEGER NOT NULL,
    token_id INTEGER NOT NULL,
    name TEXT,
    node_type TEXT,
    token_type TEXT,
    encounter_id INTEGER,
    terrain_id INTEGER,
    tile TEXT,
    space TEXT,
    x REAL, y REAL,
    visible INTEGER NOT NULL DEFAULT 0,
    clicks INTEGER NOT NULL DEFAULT 0,
    revealed_at TEXT,
    hidden_at TEXT,
    updated_at TEXT,
    PRIMARY KEY (map_id, token_id)
);
CREATE TABLE IF NOT EXISTS enemies (
    map_id INTEGER NOT NULL,
    enemy_id INTEGER NOT NULL,
    key TEXT,
    model TEXT,
    name TEXT,
    health_json TEXT,
    units_remaining INTEGER,
    exhausted INTEGER,
    elite INTEGER,
    tile TEXT,
    space TEXT,
    x REAL, y REAL,
    status TEXT,
    spawned_at TEXT,
    ended_at TEXT,
    updated_at TEXT,
    PRIMARY KEY (map_id, enemy_id)
);
CREATE TABLE IF NOT EXISTS messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    event_id INTEGER NOT NULL,
    session_id TEXT NOT NULL,
    map_id INTEGER,
    ts TEXT NOT NULL,
    round INTEGER,
    phase TEXT,
    kind TEXT NOT NULL,
    label TEXT,
    text TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS game_state (
    session_id TEXT PRIMARY KEY,
    map_id INTEGER,
    adventure TEXT,
    round INTEGER NOT NULL DEFAULT 0,
    phase TEXT,
    threat INTEGER,
    threat_max INTEGER,
    objective TEXT,
    new_map_pending INTEGER NOT NULL DEFAULT 1,
    updated_at TEXT
);
"""


def connect(db_path):
    con = sqlite3.connect(db_path, timeout=10)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA journal_mode=WAL")
    con.execute("PRAGMA synchronous=NORMAL")
    return con


def as_int(v):
    if v is None or v == "":
        return None
    if isinstance(v, bool):
        return int(v)
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def pos(ev):
    p = ev.get("pos")
    if isinstance(p, list) and len(p) >= 2:
        return p[0], p[1]
    return None, None


class Processor:
    def __init__(self, con):
        self.con = con

    # ---------- state helpers ----------

    def state(self, session_id):
        row = self.con.execute("SELECT * FROM game_state WHERE session_id=?", (session_id,)).fetchone()
        if row is None:
            self.con.execute("INSERT INTO game_state (session_id) VALUES (?)", (session_id,))
            row = self.con.execute("SELECT * FROM game_state WHERE session_id=?", (session_id,)).fetchone()
        return dict(row)

    def set_state(self, session_id, ts, **fields):
        fields["updated_at"] = ts
        cols = ", ".join(f"{k}=?" for k in fields)
        self.con.execute(f"UPDATE game_state SET {cols} WHERE session_id=?", (*fields.values(), session_id))

    def current_map(self, session_id, ts, create=True):
        st = self.state(session_id)
        if st["map_id"] is not None and not st["new_map_pending"]:
            return st["map_id"]
        if not create:
            return st["map_id"]
        cur = self.con.execute("INSERT INTO maps (session_id, started) VALUES (?, ?)", (session_id, ts))
        map_id = cur.lastrowid
        self.set_state(session_id, ts, map_id=map_id, new_map_pending=0, round=0, phase=None,
                       threat=None, objective=None, adventure=None)
        return map_id

    # ---------- main entry ----------

    def process(self, session_id, ev):
        ts = ev.get("ts", "")
        typ = ev.get("type", "")
        handler = getattr(self, "on_" + typ, None)
        map_id = None
        if handler is not None:
            map_id = handler(session_id, ts, ev)
        st = self.state(session_id)
        if map_id is None:
            map_id = st["map_id"] if not st["new_map_pending"] else None
        data = {k: v for k, v in ev.items() if k not in ("seq", "ts", "type")}
        cur = self.con.execute(
            "INSERT OR IGNORE INTO events (session_id, seq, ts, type, map_id, round, phase, data) VALUES (?,?,?,?,?,?,?,?)",
            (session_id, ev.get("seq", 0), ts, typ, map_id, st["round"], st["phase"],
             json.dumps(data, ensure_ascii=False)))
        if typ in MESSAGE_KINDS and cur.rowcount:
            self.con.execute(
                "INSERT INTO messages (event_id, session_id, map_id, ts, round, phase, kind, label, text) VALUES (?,?,?,?,?,?,?,?,?)",
                (cur.lastrowid, session_id, map_id, ts, st["round"], st["phase"], typ, ev.get("label"), ev.get("text", "")))

    # ---------- handlers ----------

    def on_session_start(self, sid, ts, ev):
        self.con.execute("UPDATE sessions SET started=?, game_version=? WHERE id=?", (ts, ev.get("game_version"), sid))
        self.state(sid)
        self.set_state(sid, ts, new_map_pending=1)

    def on_game_reset(self, sid, ts, ev):
        self.set_state(sid, ts, new_map_pending=1)

    def on_map_reset(self, sid, ts, ev):
        self.set_state(sid, ts, new_map_pending=1)

    def on_adventure_start(self, sid, ts, ev):
        map_id = self.current_map(sid, ts)
        model = ev.get("model") or {}
        adventure = ev.get("adventure") or (model.get("_name") if isinstance(model, dict) else None)
        self.con.execute("UPDATE maps SET adventure=?, model_json=?, threat_max=? WHERE id=?",
                         (adventure, json.dumps(model, ensure_ascii=False), as_int(ev.get("threat_max")), map_id))
        self.set_state(sid, ts, adventure=adventure)
        return map_id

    def on_tile(self, sid, ts, ev):
        map_id = self.current_map(sid, ts)
        x, y = pos(ev)
        visible = 1 if ev.get("visible") else 0
        explored = 1 if ev.get("explored") else 0
        spaces = ev.get("spaces")
        self.con.execute(
            """INSERT INTO tiles (map_id, tile_id, code, x, y, rot, local_rotations, section, visible, explored,
                                  spaces_json, first_seen, revealed_at, explored_at, updated_at)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
               ON CONFLICT (map_id, tile_id) DO UPDATE SET
                 code=excluded.code, x=excluded.x, y=excluded.y, rot=excluded.rot,
                 local_rotations=excluded.local_rotations, section=excluded.section,
                 visible=excluded.visible, explored=excluded.explored,
                 spaces_json=COALESCE(excluded.spaces_json, tiles.spaces_json),
                 revealed_at=COALESCE(tiles.revealed_at, excluded.revealed_at),
                 explored_at=COALESCE(tiles.explored_at, excluded.explored_at),
                 updated_at=excluded.updated_at""",
            (map_id, ev["id"], ev.get("code"), x, y, ev.get("rot"), as_int(ev.get("local_rotations")), ev.get("section"),
             visible, explored, json.dumps(spaces, ensure_ascii=False) if spaces is not None else None,
             ts, ts if visible else None, ts if visible and explored else None, ts))
        return map_id

    def on_token(self, sid, ts, ev):
        map_id = self.current_map(sid, ts)
        x, y = pos(ev)
        visible = 1 if ev.get("visible") else 0
        self.con.execute(
            """INSERT INTO tokens (map_id, token_id, name, node_type, token_type, encounter_id, terrain_id, tile, space,
                                   x, y, visible, revealed_at, hidden_at, updated_at)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
               ON CONFLICT (map_id, token_id) DO UPDATE SET
                 name=excluded.name, node_type=excluded.node_type, token_type=excluded.token_type,
                 encounter_id=excluded.encounter_id, terrain_id=excluded.terrain_id,
                 tile=COALESCE(excluded.tile, tokens.tile), space=COALESCE(excluded.space, tokens.space),
                 x=excluded.x, y=excluded.y, visible=excluded.visible,
                 revealed_at=COALESCE(tokens.revealed_at, excluded.revealed_at),
                 hidden_at=CASE WHEN excluded.visible=0 THEN excluded.updated_at ELSE NULL END,
                 updated_at=excluded.updated_at""",
            (map_id, ev["id"], ev.get("name"), ev.get("node_type"), ev.get("token_type"), as_int(ev.get("encounter_id")),
             as_int(ev.get("terrain_id")), ev.get("tile"), ev.get("space"), x, y, visible,
             ts if visible else None, None if visible else ts, ts))
        return map_id

    def on_token_click(self, sid, ts, ev):
        map_id = self.current_map(sid, ts)
        self.con.execute("UPDATE tokens SET clicks=clicks+1 WHERE map_id=? AND token_id=?", (map_id, ev.get("id")))
        return map_id

    def on_enemy(self, sid, ts, ev):
        map_id = self.current_map(sid, ts)
        x, y = pos(ev)
        status = ev.get("status", "active")
        self.con.execute(
            """INSERT INTO enemies (map_id, enemy_id, key, model, name, health_json, units_remaining, exhausted, elite,
                                    tile, space, x, y, status, spawned_at, ended_at, updated_at)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
               ON CONFLICT (map_id, enemy_id) DO UPDATE SET
                 key=excluded.key, model=excluded.model, name=COALESCE(excluded.name, enemies.name),
                 health_json=excluded.health_json, units_remaining=excluded.units_remaining,
                 exhausted=excluded.exhausted, elite=excluded.elite,
                 tile=COALESCE(excluded.tile, enemies.tile), space=COALESCE(excluded.space, enemies.space),
                 x=COALESCE(excluded.x, enemies.x), y=COALESCE(excluded.y, enemies.y),
                 status=excluded.status,
                 ended_at=CASE WHEN excluded.status='active' THEN NULL ELSE excluded.updated_at END,
                 updated_at=excluded.updated_at""",
            (map_id, ev["id"], ev.get("key"), ev.get("model"), ev.get("name"),
             json.dumps(ev.get("health")), as_int(ev.get("units_remaining")), as_int(ev.get("exhausted")),
             as_int(ev.get("elite")), ev.get("tile"), ev.get("space"), x, y, status, ts,
             None if status == "active" else ts, ts))
        return map_id

    def on_enemy_roster(self, sid, ts, ev):
        st = self.state(sid)
        map_id = st["map_id"]
        if map_id is None:
            return None
        ids = [int(i) for i in ev.get("ids") or []]
        sql = "UPDATE enemies SET status='removed', ended_at=?, updated_at=? WHERE map_id=? AND status='active'"
        if ids:
            sql += f" AND enemy_id NOT IN ({','.join('?' * len(ids))})"
        self.con.execute(sql, (ts, ts, map_id, *ids))
        return map_id

    def on_threat(self, sid, ts, ev):
        fields = {}
        if ev.get("value") is not None:
            fields["threat"] = as_int(ev["value"])
        if ev.get("max") is not None:
            fields["threat_max"] = as_int(ev["max"])
        if fields:
            self.set_state(sid, ts, **fields)

    def on_phase(self, sid, ts, ev):
        st = self.state(sid)
        phase = ev.get("phase")
        rnd = st["round"] or 0
        if phase == "HeroPhase" and st["phase"] != "HeroPhase":
            rnd += 1
        self.set_state(sid, ts, phase=phase, round=rnd)

    def on_objective(self, sid, ts, ev):
        self.set_state(sid, ts, objective=(ev.get("text") or "").strip())


class Tailer:
    def __init__(self, db_path, events_dir):
        self.db_path = db_path
        self.events_dir = Path(events_dir)
        self.con = connect(db_path)
        self.con.executescript(SCHEMA)
        self.proc = Processor(self.con)

    def poll(self):
        if not self.events_dir.is_dir():
            return 0
        total = 0
        for f in sorted(self.events_dir.iterdir()):
            m = FILE_RE.match(f.name)
            if not m:
                continue
            total += self.process_file(m.group(1), f)
        return total

    def process_file(self, sid, path):
        row = self.con.execute("SELECT file_offset FROM sessions WHERE id=?", (sid,)).fetchone()
        if row is None:
            self.con.execute("INSERT INTO sessions (id, file) VALUES (?, ?)", (sid, str(path)))
            offset = 0
        else:
            offset = row["file_offset"]
        size = path.stat().st_size
        if size <= offset:
            return 0
        with open(path, "rb") as fh:
            fh.seek(offset)
            chunk = fh.read(size - offset)
        end = chunk.rfind(b"\n")
        if end < 0:
            return 0
        lines = chunk[:end + 1].splitlines()
        count = 0
        last_seq = None
        with self.con:
            for raw in lines:
                if not raw.strip():
                    continue
                try:
                    ev = json.loads(raw.decode("utf-8"))
                except (UnicodeDecodeError, json.JSONDecodeError) as e:
                    print(f"[collector] hibas sor ({sid}): {e}")
                    continue
                self.proc.process(sid, ev)
                last_seq = ev.get("seq", last_seq)
                count += 1
            self.con.execute("UPDATE sessions SET file_offset=?, last_seq=COALESCE(?, last_seq) WHERE id=?",
                             (offset + end + 1, last_seq, sid))
        return count


# ---------------- HTTP API ----------------

def rows(con, sql, params=()):
    return [dict(r) for r in con.execute(sql, params).fetchall()]


def build_state(con):
    st = con.execute(
        "SELECT g.* FROM game_state g JOIN sessions s ON s.id=g.session_id ORDER BY s.id DESC LIMIT 1").fetchone()
    if st is None:
        return {"session": None}
    st = dict(st)
    map_id = st["map_id"]
    tiles = rows(con, "SELECT * FROM tiles WHERE map_id=? ORDER BY first_seen", (map_id,))
    for t in tiles:
        t["spaces"] = json.loads(t.pop("spaces_json") or "null")
    return {
        "session": st["session_id"],
        "map_id": map_id,
        "adventure": st["adventure"],
        "round": st["round"],
        "phase": st["phase"],
        "threat": st["threat"],
        "threat_max": st["threat_max"],
        "objective": st["objective"],
        "updated_at": st["updated_at"],
        "tiles": tiles,
        "tokens": rows(con, "SELECT * FROM tokens WHERE map_id=? AND visible=1", (map_id,)),
        "enemies": rows(con, "SELECT * FROM enemies WHERE map_id=? AND status='active'", (map_id,)),
        "messages": list(reversed(rows(
            con, "SELECT id, ts, round, phase, kind, label, text FROM messages WHERE session_id=? ORDER BY id DESC LIMIT 30",
            (st["session_id"],)))),
    }


def make_handler(db_path):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt, *args):
            pass

        def send_json(self, obj, code=200):
            body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            url = urlparse(self.path)
            q = parse_qs(url.query)
            con = connect(db_path)
            try:
                if url.path == "/api/state":
                    self.send_json(build_state(con))
                elif url.path == "/api/events":
                    after = int(q.get("after", ["0"])[0])
                    limit = min(int(q.get("limit", ["500"])[0]), 5000)
                    typ = q.get("type", [None])[0]
                    sql = "SELECT * FROM events WHERE id>?" + (" AND type=?" if typ else "") + " ORDER BY id LIMIT ?"
                    params = (after, typ, limit) if typ else (after, limit)
                    evs = rows(con, sql, params)
                    for e in evs:
                        e["data"] = json.loads(e["data"])
                    self.send_json(evs)
                elif url.path == "/api/sessions":
                    self.send_json(rows(con, "SELECT s.*, (SELECT COUNT(*) FROM events e WHERE e.session_id=s.id) AS events "
                                             "FROM sessions s ORDER BY s.id DESC"))
                else:
                    self.send_json({"error": "not found",
                                    "endpoints": ["/api/state", "/api/events?after=0&type=", "/api/sessions"]}, 404)
            finally:
                con.close()

    return Handler


def main():
    ap = argparse.ArgumentParser(description="JiME esemenygyujto")
    ap.add_argument("--events-dir", default=DEFAULT_EVENTS_DIR)
    ap.add_argument("--db", default=DEFAULT_DB)
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--once", action="store_true", help="feldolgozza a meglevo esemenyeket, majd kilep")
    args = ap.parse_args()

    os.makedirs(os.path.dirname(os.path.abspath(args.db)), exist_ok=True)
    tailer = Tailer(args.db, args.events_dir)
    n = tailer.poll()
    print(f"[collector] adatbazis: {args.db}")
    print(f"[collector] esemenyek: {args.events_dir} ({n} uj esemeny feldolgozva)")
    if args.once:
        return

    server = ThreadingHTTPServer(("127.0.0.1", args.port), make_handler(args.db))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    print(f"[collector] API: http://127.0.0.1:{args.port}/api/state")
    try:
        while True:
            n = tailer.poll()
            if n:
                print(f"[collector] +{n} esemeny")
            time.sleep(0.25)
    except KeyboardInterrupt:
        server.shutdown()


if __name__ == "__main__":
    main()
