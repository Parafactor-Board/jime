"""3D adapter: a 2D térkép MapState-jéből elrendezés-JSON a Godot nézetnek (jime3d/).

    python map_export.py                                  # a legújabb játékot követi (mint a 2D térkép)
    python map_export.py --file events_X.jsonl            # felvett játék végállapota
    python map_export.py --file events_X.jsonl --until-seq 731          # állapot egy adott eseménynél
    python map_export.py --file events_X.jsonl --until-seq 731 --only 400A,209B --replay 8
                                                          # a lapok felfedési sorrendben, 8 mp-enként jelennek meg

Kimenet: data/3d/layout.json (atomikus csere; csak tartalmi változáskor íródik újra).
A pos / rot / hexes értékek a bővítmény számai, kerekítés és becslés nélkül; a lapkép UV-leképezése
a bővítmény uv_points-ából számolt affin illesztés (uv.source = "bridge"), ennek hiányában a
tile_fit alakillesztése (uv.source = "fit").
"""

import argparse
import json
import math
import time
from datetime import datetime
from pathlib import Path

import tile_fit
from jime_narrator import Follower
from map_view import (BOARD_SIZE, EXPLORE_SIZE, HEX_R, TOKEN_ART, TOKEN_FACE_ROWS, TOKEN_FACE_ROWS_ROUND, TOKEN_SIZE,
                      TOKENS, TOKENS_DIR, MapState, uv_affine)
from settings import Settings

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_OUT = ROOT / "data" / "3d" / "layout.json"
VERSION = 1
NEIGHBOUR = 1.7648


class LayoutBuilder:
    """MapState + a felfedési sorrend, amiből determinisztikus elrendezés készül."""

    def __init__(self):
        self.state = MapState()
        self.order = {}
        self.source = None
        self.last_seq = None

    def on_event(self, ev):
        if ev.get("type") in ("map_reset", "game_reset"):
            self.order.clear()
        self.state.on_event(ev)
        if ev.get("seq") is not None:
            self.last_seq = ev["seq"]
        if ev.get("type") == "tile" and ev.get("visible") and ev["id"] not in self.order:
            self.order[ev["id"]] = len(self.order)

    def tiles(self, only=None):
        """Lapok felfedési sorrendben (a még nem látott lapok a végén, azonosító szerint)."""
        items = [(tid, t) for tid, t in self.state.tiles.items() if not only or t.get("code") in only]
        return sorted(items, key=lambda it: (self.order.get(it[0], math.inf), it[0]))

    def layout(self, only=None, limit=None):
        """limit: csak az első ennyi felfedett lap (visszajátszáshoz)."""
        items = self.tiles(only)
        if limit is not None:
            items = [it for it in items if it[0] in self.order][:limit]
        tiles = [tile_entry(tid, t, self.order.get(tid)) for tid, t in items]
        out = {
            "version": VERSION,
            "units": "jime_world",
            "axes": "x jobbra, y fel; world = (x, y) + R(rotation_deg) * hex_local",
            "hex": {"corner_radius": HEX_R, "neighbour_distance": NEIGHBOUR, "orientation": "pointy_top_local"},
            "uv_convention": "local = a * (u, v) + t; u = px / w, v = 1 - py / h",
            "adventure": self.state.adventure,
            "source": {"events_file": str(self.source) if self.source else None, "last_seq": self.last_seq},
            "tiles": tiles,
        }
        if self.state.boards:
            out["battle"] = battle_entry(self.state)
        else:
            out["map_tokens"] = map_tokens(self.state, tiles, restricted=bool(only) or limit is not None)
        return out


def token_entry(state, tid, tok):
    kind = tok.get("kind") or ""
    name = TOKEN_ART.get(kind)
    square = name in TOKEN_FACE_ROWS
    return {"id": tid, "kind": kind, "x": tok["pos"][0], "y": tok["pos"][1],
            "art": f"tokens/{name}.png" if name and (TOKENS_DIR / f"{name}.png").is_file() else None,
            "face_v": TOKEN_FACE_ROWS.get(name, TOKEN_FACE_ROWS_ROUND) / 128,
            "square": square, "size": EXPLORE_SIZE if square else HEX_R * TOKEN_SIZE,
            "rotation_deg": state.token_angle(tok), "color": TOKENS.get(kind, ("", "#cccccc"))[1],
            "visible": bool(tok.get("visible"))}


def map_tokens(state, tiles, restricted=False):
    """Only live, visible tokens. During a partial replay, only those on included, revealed tiles."""
    shown = {tile["id"] for tile in tiles if tile["visible"]}
    if not shown:
        return []
    centres = [(tid, p) for tid, t in state.tiles.items() for p in state.hex_centres(t)[0]] if restricted else []
    out = []
    for tid, tok in state.tokens.items():
        if not tok.get("visible") or not tok.get("pos"):
            continue
        if restricted and (not centres or min(centres, key=lambda it: math.dist(it[1], tok["pos"]))[0] not in shown):
            continue
        out.append(token_entry(state, tid, tok))
    return out


def battle_entry(state):
    """Battle adventures: the boards (index = the game's board index), the terrain pieces on them and the other
    tokens (enemy, search, ...): art = image under data/, face_v = the face's share of the image height."""
    terrain, tokens = [], []
    for tid, tok in state.tokens.items():
        kind = tok.get("kind") or ""
        if not tok.get("pos"):
            continue
        if kind.startswith("Terrain_"):
            terrain.append({"id": tid, "kind": kind, "name": tok.get("name"), "x": tok["pos"][0], "y": tok["pos"][1],
                            "rotation_deg": state.terrain_rotation(tok), "visible": bool(tok.get("visible"))})
            continue
        tokens.append(token_entry(state, tid, tok))
    return {
        "scene": state.battle_scene or "forest",
        "board_size": BOARD_SIZE,
        "boards": [{"index": i, "x": b["centre"][0], "y": b["centre"][1], "skin": b["skin"],
                    "visible": bool(b["visible"])} for i, b in enumerate(state.boards)],
        "terrain": terrain,
        "tokens": tokens,
    }


def tile_entry(tid, t, order):
    art = t.get("art") or {}
    texture = art.get("texture") or f"Tile{t.get('code')}"
    return {
        "id": tid,
        "code": t.get("code"),
        "texture": texture,
        "x": (t.get("pos") or [None, None])[0],
        "y": (t.get("pos") or [None, None])[1],
        "rotation_deg": t.get("rot") or 0.0,
        "visible": bool(t.get("visible")),
        "explored": bool(t.get("explored")),
        "order": order,
        "hexes": [list(h) for h in t.get("hexes") or []],
        "spaces": local_spaces(t),
        "uv": uv_mapping(texture, art.get("uv_points"), t.get("hexes") or []),
    }


def local_spaces(t):
    """A játék mezőhorgonyai (Space_n) lap-lokálisan; a hatszögközépre eső pont a hatszög pontos értékét kapja."""
    pos = t.get("pos")
    if not pos or not t.get("spaces"):
        return []
    a = math.radians(t.get("rot") or 0.0)
    c, s = math.cos(a), math.sin(a)
    out = []
    for wx, wy in t["spaces"]:
        dx, dy = wx - pos[0], wy - pos[1]
        p = [c * dx + s * dy, -s * dx + c * dy]
        near = [h for h in t.get("hexes") or [] if math.dist(h, p) < 1e-3]
        out.append(list(near[0]) if near else p)
    return out


def uv_mapping(texture, uv_points, hexes):
    fit = uv_affine(uv_points) if uv_points else None
    source = "bridge" if fit else None
    if fit is None and hexes:
        f = tile_fit.get_fit(texture, hexes)
        fit = tile_fit.uv_affine_from_fit(f) if f else None
        source = "fit" if fit else None
    if fit is None:
        return None
    a, t = fit
    return {"source": source, "a": [[float(v) for v in row] for row in a], "t": [float(v) for v in t]}


def _num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def validate_layout(layout):
    """-> hibaüzenetek listája (üres = rendben)."""
    errors = []
    if not isinstance(layout, dict):
        return ["az elrendezés nem objektum"]
    if layout.get("version") != VERSION:
        errors.append(f"ismeretlen verzió: {layout.get('version')!r}")
    tiles = layout.get("tiles")
    if not isinstance(tiles, list):
        return errors + ["a 'tiles' nem lista"]
    seen = set()
    for i, t in enumerate(tiles):
        where = f"tiles[{i}]"
        if not isinstance(t, dict):
            errors.append(f"{where}: nem objektum")
            continue
        where = f"tiles[{i}] ({t.get('code')})"
        if not isinstance(t.get("code"), str) or not t["code"]:
            errors.append(f"{where}: hiányzó lapazonosító")
        if t.get("id") in seen:
            errors.append(f"{where}: ismétlődő id {t.get('id')}")
        seen.add(t.get("id"))
        for key in ("x", "y", "rotation_deg"):
            if not _num(t.get(key)):
                errors.append(f"{where}: érvénytelen {key}: {t.get(key)!r}")
        hexes = t.get("hexes")
        if not isinstance(hexes, list) or not all(isinstance(h, list) and len(h) >= 2 and _num(h[0]) and _num(h[1])
                                                   for h in hexes):
            errors.append(f"{where}: érvénytelen hexes")
        spaces = t.get("spaces", [])
        if not isinstance(spaces, list) or not all(isinstance(p, list) and len(p) == 2 and _num(p[0]) and _num(p[1])
                                                   for p in spaces):
            errors.append(f"{where}: érvénytelen spaces")
        uv = t.get("uv")
        if uv is not None:
            a, off = uv.get("a"), uv.get("t")
            ok = (isinstance(a, list) and len(a) == 2 and all(isinstance(r, list) and len(r) == 2 and all(map(_num, r))
                                                                for r in a)
                  and isinstance(off, list) and len(off) == 2 and all(map(_num, off)))
            if not ok or abs(a[0][0] * a[1][1] - a[0][1] * a[1][0]) < 1e-12:
                errors.append(f"{where}: érvénytelen uv-transzformáció")
    map_entries = layout.get("map_tokens", [])
    if not isinstance(map_entries, list):
        errors.append("map_tokens: nem lista")
    else:
        for i, t in enumerate(map_entries):
            if not isinstance(t, dict) or type(t.get("id")) is not int \
                    or not all(_num(t.get(k)) for k in ("x", "y", "size", "rotation_deg")) or t["size"] <= 0:
                errors.append(f"map_tokens[{i}]: érvénytelen jelző")
    battle = layout.get("battle")
    if battle is not None:
        if not isinstance(battle, dict) or not isinstance(battle.get("boards"), list) \
                or not isinstance(battle.get("terrain"), list):
            return errors + ["battle: érvénytelen szerkezet"]
        for i, b in enumerate(battle["boards"]):
            if not isinstance(b, dict) or not all(_num(b.get(k)) for k in ("x", "y")):
                errors.append(f"battle.boards[{i}]: érvénytelen tábla")
        for i, t in enumerate(battle["terrain"]):
            if not isinstance(t, dict) or not all(_num(t.get(k)) for k in ("x", "y", "rotation_deg")):
                errors.append(f"battle.terrain[{i}]: érvénytelen tereptárgy")
        for i, t in enumerate(battle.get("tokens", [])):
            if not isinstance(t, dict) or not all(_num(t.get(k)) for k in ("x", "y", "size", "rotation_deg")):
                errors.append(f"battle.tokens[{i}]: érvénytelen zseton")
    return errors


def write_layout(layout, out):
    """Atomikus írás; False, ha a tartalom nem változott."""
    body = json.dumps(layout, ensure_ascii=False, indent=1)
    out = Path(out)
    if out.is_file() and out.read_text(encoding="utf-8") == body:
        return False
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(".tmp")
    tmp.write_text(body, encoding="utf-8")
    tmp.replace(out)
    return True


def _emit(builder, out, only, limit=None):
    layout = builder.layout(only, limit)
    errors = validate_layout(layout)
    if errors:
        for e in errors:
            print(f"HIBA: {e}", flush=True)
        return
    if write_layout(layout, out):
        shown = [t["code"] for t in layout["tiles"] if t["visible"]]
        print(f"{datetime.now():%H:%M:%S} elrendezés: {len(shown)} látható lap {shown} -> {out}", flush=True)


def main():
    s = Settings.load()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--events-dir", default=s.events_dir)
    ap.add_argument("--file", help="felvett eseményfájl a követés helyett")
    ap.add_argument("--out", default=str(DEFAULT_OUT))
    ap.add_argument("--only", help="csak ezek a lapkódok, vesszővel (pl. 400A,209B)")
    ap.add_argument("--until-seq", type=int, metavar="N", help="--file mellett: csak az N. eseményig olvas")
    ap.add_argument("--replay", type=float, metavar="MP",
                    help="--file mellett: a lapok felfedési sorrendben, ennyi másodpercenként jelennek meg")
    args = ap.parse_args()
    only = set(args.only.split(",")) if args.only else None

    builder = LayoutBuilder()
    if args.file:
        builder.source = Path(args.file)
        for line in builder.source.read_text(encoding="utf-8").splitlines():
            try:
                ev = json.loads(line)
            except ValueError:
                continue
            if args.until_seq is not None and (ev.get("seq") or 0) > args.until_seq:
                break
            builder.on_event(ev)
        if args.replay is None:
            _emit(builder, args.out, only)
            return
        total = sum(1 for tid, _ in builder.tiles(only) if tid in builder.order)
        for k in range(1, total + 1):
            _emit(builder, args.out, only, limit=k)
            if k < total:
                time.sleep(args.replay)
        return

    follower = Follower(args.events_dir, from_start=True)
    print(f"követés: {args.events_dir}  (leállítás: Ctrl+C)", flush=True)
    try:
        while True:
            path = follower.path
            events = follower.poll()
            if follower.path != path:
                builder = LayoutBuilder()
                builder.source = follower.path
            for ev in events:
                builder.on_event(ev)
            _emit(builder, args.out, only)
            time.sleep(0.5)
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
