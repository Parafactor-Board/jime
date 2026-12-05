"""Live map window (test feature): revealed tiles, tokens, enemies and threat from the JimeBridge events.

    python map_view.py                      # follows the newest events file, like the narrator
    python map_view.py --file events_X.jsonl

In the window: F11 / double click = full screen, Esc = leave full screen. Monitor, full screen and
orientation come from the settings (narrator GUI, "Térkép" tab).
Tile art: data/tiles/Tile<code>.png (tools/find_tile_art.py --export); placed with the UV points the
bridge (1.1+) reports. Older event files without them fall back to drawn hexes.
"""

import argparse
import json
import math
import random
import re
import sys
import threading
import time
import tkinter as tk
from datetime import datetime
from pathlib import Path

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageEnhance, ImageOps, ImageTk

import screens
import tile_fit
from jime_narrator import Follower
from i18n import _
from settings import Settings

TILES_DIR = Path(__file__).resolve().parent.parent / "data" / "tiles"
TOKENS_DIR = Path(__file__).resolve().parent.parent / "data" / "tokens"   # tools/find_token_art.py --export
HEX_R = tile_fit.HEX_R         # pointy-top hexes, corner radius in game units
SPACE_HEX_R = HEX_R
FADE_S = 0.9
POP_S = 0.5
CAMERA_EASE = 0.12
EDGE_PX = 6                    # free border around the map
ROTATE_GAIN = 1.12             # automatic orientation turns the map only if it gets at least this much bigger
ROTATIONS = (0, 90, 180, 270)
SCALE_STEP = 1.06              # tile art is re-rendered only when the zoom changes by this factor
ZOOM_STEP, ZOOM_MIN, ZOOM_MAX = 1.1, 0.5, 4.0   # the user's zoom on top of the fit (mouse wheel / control panel)
BASE_SCALE = 100.0             # px per game unit of the pre-rotated art (the textures have ~102)
FRAME_MS = 33
BG = "#16150f"
TILE_COLORS = ["#5b7a3a", "#6d8a45", "#4f6b3a", "#7a8c4a", "#8a7d4f", "#6b6a3f", "#55734f", "#7d7046"]
UNEXPLORED_TINT = "#8c7a5a"
DEV_OUTLINE = "#5fb8d9"
TOKENS = {
    "Circle_Search": ("?", "#e8c547"),
    "Circle_Explore": ("!", "#6fb3e0"),
    "Circle_Person": ("☺", "#e07a5f"),
    "Circle_Dwarf": ("☺", "#e07a5f"),
    "Circle_Elf": ("☺", "#9ad17f"),
    "Circle_Hobbit": ("☺", "#f2a65a"),
    "Circle_Threat": ("☠", "#c0392b"),
    "Circle_Fight": ("⚔", "#c0392b"),
}
TOKEN_ART = {
    "Circle_Search": "Search-Token",
    "Circle_Explore": "Explore-Token",
    "Circle_Person": "Human-Token",
    "Circle_Human": "Human-Token",
    "Circle_Dwarf": "Dwarf-Token",
    "Circle_Elf": "Elf-Token",
    "Circle_Hobbit": "Hobbit-Token",
    "Circle_Threat": "Threat-Token",
}
TOKEN_SIZE = 1.15              # token diameter in HEX_R units
EXPLORE_SIZE = 0.98            # explore token side in world units; it must hide the 0.90 grey square on the tile
EXPLORE_SQUARE_TILT = -30.0    # fallback angle of that square to the tile when the tile has no UV points
# The top rows of a 128 px token texture are its face (squashed to that height); below them is the rim strip.
TOKEN_FACE_ROWS = {"Explore-Token": 111, "Darkness-Token": 115, "Fortified Token": 115,
                   "Difficult Terrain Token": 115}
TOKEN_FACE_ROWS_ROUND = 119
TOKEN_CORNER_RADIUS = 0.12     # square tokens' corner radius, as a fraction of their side
# Round token faces run past the texture's left and right edges (the game hides that under the rim): cut a circle
# this much inside the face, as a fraction of its diameter, and draw a thin dark rim around it.
TOKEN_ROUND_INSET = 0.025
TOKEN_RIM = (34, 30, 26, 220)
TOKEN_RIM_WIDTH = 0.035
MAP_ART_DIR = Path(__file__).resolve().parent.parent / "data" / "map"   # tools/find_map_art.py
CLOUD_SIZE = 1.28 * 9.75       # CloudGroup prefab: 128 px sprite at 100 px/unit on a quad scaled 9.75
CLOUD_ALPHA = 0.297            # its SpriteRenderer colour
CLOUD_DISSIPATE_S = 1.5        # Cloud_Dissipate: the cloud rises towards the camera and is gone
CLOUD_RISE_GROW = 0.8          # how much bigger it gets while rising
FOG_RES = 0.5                  # the fog is soft, so it is composed at half resolution
BACKDROP_COLOR = (27, 15, 8)   # the game's board background, measured on screenshots
BACKDROP_GRAIN = 0.55          # how strongly the leather texture shows
BACKDROP_INK = 0.45            # how much the Middle-earth map lines darken the leather
# Where the Middle-earth map lies in the world, as it looks from the game camera: fitted to a screenshot of the
# game (Bandit Hunt) by matching its lines. The scene says 180 units at (0.30, 0.36); the perspective camera
# shows the plane, lying deeper than the tiles, smaller and shifted.
BACKDROP_MAP_SIZE = 161.0
BACKDROP_MAP_CENTRE = (2.875, -0.75)
# Battle adventures have no tiles but BBManager's two 10x10 boards, the same in every battle scene.
BOARD_SIZE = 10.0
BOARD_CENTRES = [(0.0, 0.0), (10.0, 0.0)]
BOARD_SKINS = {"Grass": "board_grass", "Quarry": "board_quarry", "Town": "board_town"}
BOARD_DEFAULT_SKINS = ["Grass", "Town"]   # until bridge 1.3 reports the adventure's BoardSettings
# Terrain pieces: the game's 2D tokens with their board size (tools/export_battle_3d.py), or the 3D boards and
# pieces seen from above (jime3d/tools/render_battle_sprites.gd); rotations of old event files from the prefabs.
TERRAIN_2D_DIR = MAP_ART_DIR / "terrain"
BATTLE_3D_DIR = MAP_ART_DIR / "battle3d"
BATTLE_INDEX = MAP_ART_DIR.parent / "3d" / "battle" / "index.json"
# battle scenes (BattleBoard_<Scene>.unity) and a guess from the rest area for files without the bridge's scene name
BATTLE_SCENES = {"BattleBoard_Forest": "forest", "BattleBoard_Rock": "rock", "BattleBoard_Town": "town"}
REST_AREA_SCENES = {"Forest": "forest", "Mountain": "rock", "Cave": "rock", "Mine": "rock", "Town": "town",
                    "City": "town", "Village": "town"}
PHASES = {"HeroPhase": _("hősök fázisa"), "ShadowPhase": _("árnyékfázis"), "RallyPhase": _("gyülekezés")}
SETUP_WINDOW_S = 10.0          # the game lays out the adventure's tiles ~3 s before its own game_reset


def _event_time(ev):
    try:
        return datetime.fromisoformat(ev["ts"]).timestamp()
    except (KeyError, TypeError, ValueError):
        return None


def _mix(c1, c2, t):
    a = [int(c1[i:i + 2], 16) for i in (1, 3, 5)]
    b = [int(c2[i:i + 2], 16) for i in (1, 3, 5)]
    return "#" + "".join(f"{round(x + (y - x) * t):02x}" for x, y in zip(a, b))


def _ease_out_back(t):
    t = min(1.0, max(0.0, t))
    c = 1.70158
    return 1 + (c + 1) * (t - 1) ** 3 + c * (t - 1) ** 2


def _rotate(rot_deg, x, y):
    a = math.radians(rot_deg or 0.0)
    return x * math.cos(a) - y * math.sin(a), x * math.sin(a) + y * math.cos(a)


def choose_rotation(setting, current, scale_at):
    """View rotation in degrees. setting: "auto" or one of ROTATIONS; scale_at(rot) -> fitted zoom.

    Auto picks 0° or 90°, whichever shows the board bigger; it leaves the current one only for a clear gain,
    so a small window resize does not flip the map back and forth.
    """
    if setting != "auto":
        try:
            rot = int(setting)
        except (TypeError, ValueError):
            rot = 0
        return rot if rot in ROTATIONS else 0
    current = current if current in (0, 90) else 0
    other = 90 - current
    return other if scale_at(other) > scale_at(current) * ROTATE_GAIN else current


def parse_geometry(geometry):
    m = re.match(r"(\d+)x(\d+)\+(-?\d+)\+(-?\d+)", geometry or "")
    return tuple(int(v) for v in m.groups()) if m else None


def uv_affine(uv_points):
    """Fits local = A @ (u, v) + t from the bridge's [x, y, u, v] samples; None if degenerate."""
    pts = np.array(uv_points, dtype=float)
    if len(pts) < 3:
        return None
    m = np.column_stack([pts[:, 2], pts[:, 3], np.ones(len(pts))])
    sol, _, rank, _ = np.linalg.lstsq(m, pts[:, :2], rcond=None)
    if rank < 3:
        return None
    return sol[:2].T, sol[2]  # A (2x2), t (2,)


class MapState:
    """What the board looks like now; fed with bridge events in order."""

    def __init__(self):
        self.adventure = None
        self.reset()

    def reset(self):
        self.tiles = {}
        self.boards = []   # battle adventures: [{"centre", "skin", "visible"}], index = BBManager board index
        self.battle_scene = None
        self.tokens = {}
        self.enemies = {}
        self.threat = None
        self.threat_max = None
        self.round = 0
        self.phase = None
        self.version = 0

    def on_event(self, ev):
        typ = ev.get("type")
        now = time.monotonic()
        if typ in ("map_reset", "game_reset"):
            at = _event_time(ev)
            setup = {tid: t for tid, t in self.tiles.items()
                     if at is not None and t.get("at") is not None and 0 <= at - t["at"] <= SETUP_WINDOW_S}
            self.reset()
            self.tiles.update(setup)
        elif typ == "adventure_start":
            model = ev.get("model") or {}
            self.adventure = ev.get("adventure") or (model.get("_name") if isinstance(model, dict) else None)
            if ev.get("threat_max") is not None:
                self.threat_max = ev["threat_max"]
            battle = isinstance(model, dict) and model.get("Type") == "Battleboard"
            self.boards = [{"centre": c, "skin": s, "visible": True}
                           for c, s in zip(BOARD_CENTRES, BOARD_DEFAULT_SKINS)] if battle else []
            self.battle_scene = REST_AREA_SCENES.get(model.get("RestAreaType"), "forest") if battle else None
        elif typ == "battleboard":
            skins = [s for s in ev.get("skins") or [] if s in BOARD_SKINS]
            visibility = ev.get("visibility") or []
            self.boards = [{"centre": c, "skin": s,
                            "visible": bool(visibility[i]) if i < len(visibility) else True}
                           for i, (c, s) in enumerate(zip(BOARD_CENTRES, skins))]
            scenes = [BATTLE_SCENES[b.get("scene")] for b in ev.get("boards") or [] if b.get("scene") in BATTLE_SCENES]
            if scenes:
                self.battle_scene = scenes[0]
        elif typ == "board_visibility" or (typ == "script" and ev.get("action") == "SetBoardVisibility"):
            data = ev if typ == "board_visibility" else ev.get("data") or {}
            index = data.get("board", data.get("BoardIndex"))
            if not isinstance(index, int) or not 0 <= index < len(self.boards):
                return
            self.boards[index]["visible"] = bool(data.get("visible", data.get("Visible")))
        elif typ == "tile":
            tile = self.tiles.setdefault(ev["id"], {"born": None, "spaces": [], "hexes": [], "art": None})
            tile.update(code=ev.get("code"), pos=ev.get("pos"), rot=ev.get("rot") or 0.0,
                        visible=bool(ev.get("visible")), explored=bool(ev.get("explored")))
            tile["at"] = _event_time(ev)
            if not tile["visible"]:
                tile["hidden_seen"] = True
            if ev.get("spaces"):
                seen, spaces = set(), []
                for s in ev["spaces"]:
                    key = (round(s["pos"][0], 2), round(s["pos"][1], 2))
                    if key not in seen:
                        seen.add(key)
                        spaces.append(s["pos"])
                tile["spaces"] = spaces
            if ev.get("hexes"):
                tile["hexes"] = ev["hexes"]
            if ev.get("art"):
                tile["art"] = ev["art"]
            if tile["visible"] and tile["born"] is None:
                tile["born"] = now
        elif typ == "token":
            tok = self.tokens.setdefault(ev["id"], {"born": None})
            tok.update(kind=ev.get("token_type"), name=ev.get("name"), pos=ev.get("pos"), rot=ev.get("rot"),
                       visible=bool(ev.get("visible")))
            tok["born"] = now if tok["visible"] else None
        elif typ == "enemy":
            if ev.get("status") == "defeated":
                self.enemies.pop(ev["id"], None)
            else:
                self.enemies[ev["id"]] = {"name": ev.get("name") or ev.get("model"), "health": ev.get("health"),
                                          "units": ev.get("units_remaining"), "pos": ev.get("pos")}
        elif typ == "enemy_roster":
            ids = {int(i) for i in ev.get("ids") or []}
            for eid in [e for e in self.enemies if e not in ids]:
                del self.enemies[eid]
        elif typ == "threat":
            if ev.get("value") is not None:
                self.threat = ev["value"]
            if ev.get("max") is not None:
                self.threat_max = ev["max"]
        elif typ == "phase":
            if ev.get("phase") == "HeroPhase" and self.phase != "HeroPhase":
                self.round += 1
            self.phase = ev.get("phase")
        else:
            return
        self.version += 1

    def terrain_rotation(self, tok):
        """Degrees: the bridge's "rot" (1.3+), else the node's turn in the scenario prefab, else 0."""
        rot = tok.get("rot")
        if isinstance(rot, (int, float)) and not isinstance(rot, bool) and math.isfinite(rot):
            return float(rot)
        return float(terrain_rotation(self.adventure, tok.get("name")) or 0.0)

    @staticmethod
    def hex_centres(tile):
        """World centres of the tile's hexes (exact with bridge 1.1+, else the token spaces)."""
        px, py = tile.get("pos") or (0.0, 0.0)
        if tile.get("hexes"):
            return [(px + dx, py + dy) for dx, dy in (_rotate(tile["rot"], h[0], h[1]) for h in tile["hexes"])], HEX_R
        pts = tile["spaces"] or ([tile["pos"]] if tile.get("pos") else [])
        return [tuple(p) for p in pts], SPACE_HEX_R

    def visible_points(self):
        for tile in self.tiles.values():
            if tile.get("visible"):
                yield from self.hex_centres(tile)[0]

    def board_points(self):
        """Every tile of the adventure, hidden ones included: bridge 1.1 reports them at the start in their final
        place, so the frame fixed on them does not move when a tile is revealed. Older files: revealed tiles only.
        Battle adventures: the corners of their boards."""
        half = BOARD_SIZE / 2
        for board in self.boards:
            if board["visible"]:
                cx, cy = board["centre"]
                yield from ((cx + dx, cy + dy) for dx in (-half, half) for dy in (-half, half))
        if any(t.get("hidden_seen") for t in self.tiles.values()):
            for tile in self.tiles.values():
                if tile.get("pos"):
                    yield from self.hex_centres(tile)[0]
        else:
            yield from self.visible_points()

    def token_angle(self, tok):
        """World angle of an explore token: it lies on the grey square printed on its tile, which turns with the
        tile's texture (its u axis). Other tokens are round and stay upright."""
        if tok.get("kind") != "Circle_Explore" or not tok.get("pos"):
            return 0.0
        if "angle" in tok:
            return tok["angle"]
        px, py = tok["pos"]
        tiles = [t for t in self.tiles.values() if t.get("pos")]
        if not tiles:
            return 0.0
        tile = min(tiles, key=lambda t: min((cx - px) ** 2 + (cy - py) ** 2 for cx, cy in self.hex_centres(t)[0]))
        fit = uv_affine((tile.get("art") or {}).get("uv_points") or [])
        if fit is not None:
            a = fit[0]
            angle = math.degrees(math.atan2(a[1, 0], a[0, 0])) + (tile.get("rot") or 0.0)
        else:
            angle = (tile.get("rot") or 0.0) + EXPLORE_SQUARE_TILT
        tok["angle"] = angle % 360
        return tok["angle"]

    def clouds(self, now):
        """Fog like the game's: (centre, rotation, rise) per tile that is hidden or was revealed in the last
        CLOUD_DISSIPATE_S; rise goes 0 -> 1 while the cloud blows away. Only bridge 1.1+ reports hidden tiles."""
        for tid, tile in self.tiles.items():
            if not tile.get("hidden_seen") or not tile.get("pos"):
                continue
            if tile.get("visible"):
                if not tile["born"] or now - tile["born"] >= CLOUD_DISSIPATE_S:
                    continue
                rise = (now - tile["born"]) / CLOUD_DISSIPATE_S
            else:
                rise = 0.0
            centres = self.hex_centres(tile)[0]
            xs, ys = [p[0] for p in centres], [p[1] for p in centres]
            centre = ((min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2)
            yield centre, random.Random(f"{tid}").uniform(0, 360), rise


class TileArt:
    """Tile textures placed on the board.

    A worker thread fits and rotates each (texture, rotation) once at BASE_SCALE ("base"); drawing only
    resizes that base to the current zoom, so a frame costs milliseconds.
    """

    def __init__(self):
        self.bases = {}      # (texture, rot) -> {"explored": img, "sepia": img, "x0", "y0"} | None (pending/none)
        self.photos = {}
        self.on_ready = None
        self.queue = []
        self.queue_lock = threading.Lock()
        self.wake = threading.Event()
        threading.Thread(target=self._worker, daemon=True).start()

    def _request(self, key, tile):
        if key in self.bases:
            return
        self.bases[key] = None
        job = (key, (tile.get("art") or {}).get("uv_points"), list(tile.get("hexes") or []))
        with self.queue_lock:
            self.queue.append(job)
        self.wake.set()

    def _worker(self):
        while True:
            self.wake.wait()
            with self.queue_lock:
                job = self.queue.pop(0) if self.queue else None
                if not self.queue:
                    self.wake.clear()
            if job is None:
                continue
            key, uv_points, hexes = job
            try:
                base = self._build(key, uv_points, hexes)
            except Exception:
                base = None
            if base is not None:
                self.bases[key] = base
                if self.on_ready:
                    self.on_ready()

    def _build(self, key, uv_points, hexes):
        texture, rot_deg = key
        path = TILES_DIR / f"{texture}.png"
        if not path.is_file():
            return None
        fit = uv_affine(uv_points) if uv_points else None
        if not fit and hexes:
            f = tile_fit.get_fit(texture, hexes)
            fit = tile_fit.uv_affine_from_fit(f) if f else None
        if not fit:
            return None
        img = Image.open(path).convert("RGBA")
        a_uv, t = fit
        w, h = img.size
        a = math.radians(rot_deg or 0.0)
        rot = np.array([[math.cos(a), -math.sin(a)], [math.sin(a), math.cos(a)]])
        # pixel (px, py) -> uv (px/w, 1 - py/h) -> local -> rotated world offset -> screen offset (y down)
        to_uv = np.array([[1.0 / w, 0.0], [0.0, -1.0 / h]])
        lin = np.diag([BASE_SCALE, -BASE_SCALE]) @ rot @ a_uv @ to_uv
        off = np.diag([BASE_SCALE, -BASE_SCALE]) @ rot @ (a_uv @ np.array([0.0, 1.0]) + t)
        corners = np.array([[0, 0], [w, 0], [0, h], [w, h]], dtype=float)
        scr = corners @ lin.T + off
        x0, y0 = np.floor(scr.min(axis=0))
        x1, y1 = np.ceil(scr.max(axis=0))
        size = (max(1, int(x1 - x0)), max(1, int(y1 - y0)))
        inv = np.linalg.inv(lin)
        shift = inv @ (np.array([x0, y0]) - off)
        data = (inv[0, 0], inv[0, 1], shift[0], inv[1, 0], inv[1, 1], shift[1])
        out = img.transform(size, Image.AFFINE, data, resample=Image.BICUBIC)
        return {"explored": out, "sepia": self._sepia(out), "x0": float(x0), "y0": float(y0)}

    @staticmethod
    def _sepia(img):
        gray = ImageOps.grayscale(img)
        tinted = ImageOps.colorize(gray, "#2b2218", "#d9c7a0").convert("RGBA")
        tinted = ImageEnhance.Brightness(tinted).enhance(0.8)
        tinted.putalpha(img.getchannel("A"))
        return tinted

    def render(self, tile, scale, fade, exact=True, view_rot=0):
        """-> (PhotoImage, dx, dy) relative to the tile origin on screen, or None while/if no art is available.

        exact=False (camera moving) snaps the zoom to SCALE_STEP so the cache is reused during the move.
        view_rot turns the whole board (full-screen auto rotation).
        """
        texture = (tile.get("art") or {}).get("texture") or f"Tile{tile.get('code')}"
        key = (texture, round(((tile.get("rot") or 0.0) + view_rot) % 360, 1))
        base = self.bases.get(key)
        if base is None:
            self._request(key, tile)
            return None
        step = scale if exact else SCALE_STEP ** round(math.log(scale, SCALE_STEP))
        look = "explored" if tile.get("explored") else "sepia"
        fade_q = round(min(1.0, fade) * 10) / 10
        pkey = (key, round(step, 3), look, fade_q)
        hit = self.photos.get(pkey)
        if hit is not None:
            return hit
        src = base[look]
        k = step / BASE_SCALE
        size = (max(1, round(src.width * k)), max(1, round(src.height * k)))
        out = src.resize(size, Image.BILINEAR if k > 0.5 else Image.BOX)
        if fade_q < 1.0:
            out.putalpha(out.getchannel("A").point(lambda v: int(v * fade_q)))
        result = (ImageTk.PhotoImage(out), base["x0"] * k, base["y0"] * k)
        if len(self.photos) > 300:
            self.photos.clear()
        self.photos[pkey] = result
        return result


def fill_white_corners(img, box=8, white=180):
    """Square token textures keep the white page behind their rounded corners; paint it over with the rim."""
    px = np.asarray(img).copy()
    h, w = px.shape[:2]
    for ys, xs, inner in ((slice(0, box), slice(0, box), (box, box)),
                          (slice(0, box), slice(w - box, w), (box, w - 1 - box)),
                          (slice(h - box, h), slice(0, box), (h - 1 - box, box)),
                          (slice(h - box, h), slice(w - box, w), (h - 1 - box, w - 1 - box))):
        corner = px[ys, xs]
        corner[corner[..., :3].min(axis=2) > white] = px[inner]
    return Image.fromarray(px)


def round_corners(img, radius, supersample=4):
    """Cut the corners of a square token to the given radius (in pixels of img), antialiased."""
    w, h = img.size
    mask = Image.new("L", (w * supersample, h * supersample), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, w * supersample - 1, h * supersample - 1),
                                           radius * supersample, fill=255)
    mask = mask.resize((w, h), Image.LANCZOS)
    out = img.copy()
    out.putalpha(ImageChops.multiply(img.getchannel("A"), mask))
    return out


def round_token(img, inset=TOKEN_ROUND_INSET, rim=TOKEN_RIM, rim_width=TOKEN_RIM_WIDTH, supersample=4):
    """Cut a round token face to a circle (antialiased) and outline it with a dark rim."""
    w, h = img.size
    ss = supersample
    box = (w * inset * ss, h * inset * ss, w * (1 - inset) * ss - 1, h * (1 - inset) * ss - 1)
    mask = Image.new("L", (w * ss, h * ss), 0)
    ImageDraw.Draw(mask).ellipse(box, fill=255)
    ring = Image.new("L", (w * ss, h * ss), 0)
    ImageDraw.Draw(ring).ellipse(box, outline=255, width=max(1, round(min(w, h) * rim_width * ss)))
    mask = mask.reduce(ss)
    ring = ring.reduce(ss)
    out = img.copy()
    out.putalpha(ImageChops.multiply(img.getchannel("A"), mask))
    edge = Image.new("RGBA", (w, h), rim[:3] + (0,))
    edge.putalpha(ImageChops.multiply(ring, Image.new("L", (w, h), rim[3])))
    return Image.alpha_composite(out, edge)


class TokenArt:
    """The game's own token images, resized per on-screen diameter; None where no image exists."""

    def __init__(self):
        self.sources = {}
        self.photos = {}

    def render(self, kind, diameter, angle=0.0):
        """diameter: on-screen size of the face; angle: counter-clockwise screen rotation in degrees."""
        name = TOKEN_ART.get(kind)
        if name is None:
            return None
        if name not in self.sources:
            path = TOKENS_DIR / f"{name}.png"
            face = None
            if path.is_file():
                img = Image.open(path).convert("RGBA")
                rows = TOKEN_FACE_ROWS.get(name, TOKEN_FACE_ROWS_ROUND)
                face = img.crop((0, 0, img.width, round(img.height * rows / 128)))
                if name in TOKEN_FACE_ROWS:
                    face = fill_white_corners(face)
            self.sources[name] = face
        src = self.sources[name]
        if src is None:
            return None
        size = max(4, int(round(diameter)))
        angle = round(angle) % 360
        key = (name, size, angle)
        photo = self.photos.get(key)
        if photo is None:
            if len(self.photos) > 200:
                self.photos.clear()
            img = src.resize((size, size), Image.LANCZOS)
            if name in TOKEN_FACE_ROWS:
                img = round_corners(img, size * TOKEN_CORNER_RADIUS)
            else:
                img = round_token(img)
            if angle:
                img = img.rotate(angle, Image.BICUBIC, expand=True)
            photo = ImageTk.PhotoImage(img)
            self.photos[key] = photo
        return photo


class FogLayer:
    """The game's fog: one cloud over every hidden tile, blown away when the tile is revealed.

    The clouds are composed into a single half-resolution image, rebuilt only when they change.
    """

    def __init__(self):
        path = MAP_ART_DIR / "cloud.png"
        self.sprite = Image.open(path).convert("RGBA") if path.is_file() else None
        self.sprites = {}
        self.key = None
        self.photo = None

    def _cloud(self, size, rot, alpha):
        key = (size, rot, alpha)
        img = self.sprites.get(key)
        if img is None:
            if len(self.sprites) > 120:
                self.sprites.clear()
            img = self.sprite.resize((size, size), Image.BILINEAR).rotate(rot, Image.BILINEAR, expand=True)
            img.putalpha(img.getchannel("A").point(lambda v: int(v * alpha / 100)))
            self.sprites[key] = img
        return img

    def render(self, clouds, w, h):
        """clouds: [(screen x, y, diameter px, rotation deg, opacity 0..1)] -> PhotoImage or None."""
        if self.sprite is None or not clouds:
            return None
        k = FOG_RES
        items = tuple((round(x * k), round(y * k), max(2, round(d * k)), round(rot) % 360, round(a * 100))
                      for x, y, d, rot, a in clouds if a > 0.01)
        key = (items, w, h)
        if key == self.key:
            return self.photo
        lw, lh = max(1, round(w * k)), max(1, round(h * k))
        margin = max((d for _, _, d, _, _ in items), default=0)
        layer = Image.new("RGBA", (lw + 2 * margin, lh + 2 * margin), (0, 0, 0, 0))
        for x, y, d, rot, a in items:
            img = self._cloud(d, rot, a)
            px, py = x + margin - img.width // 2, y + margin - img.height // 2
            if -img.width < px - margin < lw and -img.height < py - margin < lh:
                layer.alpha_composite(img, (max(0, px), max(0, py)), (max(0, -px), max(0, -py)))
        layer = layer.crop((margin, margin, margin + lw, margin + lh)).resize((w, h), Image.BILINEAR)
        self.key, self.photo = key, ImageTk.PhotoImage(layer)
        return self.photo


_json_cache = {}


def read_json(path):
    """A JSON file, re-read when it changes; {} if missing or broken."""
    path = Path(path)
    try:
        mtime = path.stat().st_mtime
    except OSError:
        return {}
    cached = _json_cache.get(path)
    if cached is None or cached[0] != mtime:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            data = {}
        cached = _json_cache[path] = (mtime, data if isinstance(data, dict) else {})
    return cached[1]


def terrain_rotation(adventure, name):
    """A terrain node's turn in the scenario prefab (for event files before bridge 1.3), degrees; None if unknown."""
    return (read_json(BATTLE_INDEX).get("terrain_rotations") or {}).get(adventure or "", {}).get(name or "")


class BoardArt:
    """Battle boards: the 2D skin (tools/find_map_art.py: board_<skin>.png, cropped to the 10x10 board), or the 3D
    board with its surroundings seen from above (battle3d/index.json), per screen size."""

    def __init__(self):
        self.sources = {}
        self.photos = {}

    def _source(self, skin, scene, index, three_d):
        """-> (image, width in units) or None."""
        if three_d:
            entry = (read_json(BATTLE_3D_DIR / "index.json").get("boards") or {}).get(f"{index}/{skin}")
            if entry:
                key = ("3d", entry["file"])
                if key not in self.sources:
                    path = BATTLE_3D_DIR / entry["file"]
                    self.sources[key] = (Image.open(path).convert("RGBA"), float(entry["width"])) \
                        if path.is_file() else None
                if self.sources[key] is not None:
                    return self.sources[key]
        name = BOARD_SKINS.get(skin)
        if name is None:
            return None
        if name not in self.sources:
            path = MAP_ART_DIR / f"{name}.png"
            self.sources[name] = (Image.open(path).convert("RGBA"), BOARD_SIZE) if path.is_file() else None
        return self.sources[name]

    def render(self, skin, scale, view_rot, scene=None, index=0, three_d=False, keep=None, exact=True):
        """scale: px per unit. keep: (x0, x1) the part to draw, in units from the board centre (the 3D boards'
        surroundings reach onto the neighbour board). exact=False (camera moving): the zoom snaps to SCALE_STEP
        steps, so the big image is not resized every frame. -> (photo, x offset of its centre in units) or None."""
        src = self._source(skin, scene, index, three_d)
        if src is None:
            return None
        if not exact:
            scale = SCALE_STEP ** round(math.log(scale) / math.log(SCALE_STEP))
        img, width = src
        x0, x1 = keep or (-width / 2, width / 2)
        x0, x1 = max(x0, -width / 2), min(x1, width / 2)
        key = (id(img), round(scale, 3), view_rot % 360, x0, x1)
        cached = self.photos.get(key)
        if cached is None:
            if len(self.photos) > 12:
                self.photos.clear()
            ppu = img.width / width
            part = img.crop((round((x0 + width / 2) * ppu), 0, round((x1 + width / 2) * ppu), img.height))
            size = (max(4, int(round((x1 - x0) * scale))), max(4, int(round(img.height / ppu * scale))))
            part = part.resize(size, Image.LANCZOS)
            if view_rot % 360:
                part = part.rotate(view_rot % 360, Image.BICUBIC, expand=True)
            cached = self.photos[key] = (ImageTk.PhotoImage(part), (x0 + x1) / 2)
        return cached


class TerrainArt:
    """Terrain pieces on the battle boards: the game's 2D token or the 3D piece seen from above, image up = world +y,
    sized in world units; None where neither exists."""

    def __init__(self):
        self.sources = {}
        self.photos = {}

    @staticmethod
    def _entry(kind, use_3d):
        folder = BATTLE_3D_DIR if use_3d else TERRAIN_2D_DIR
        return folder, (read_json(folder / "index.json").get("terrain" if use_3d else "tokens") or {}).get(kind)

    def frame(self, kind, three_d, now):
        """Animated pieces (the 3D camp fire): the frame number at time now, else None."""
        if not three_d:
            return None
        _, entry = self._entry(kind, True)
        frames = (entry or {}).get("frames")
        return int(now * float(entry.get("fps", 10.0))) % len(frames) if frames else None

    def _source(self, kind, three_d, now=0.0):
        for use_3d in ((True, False) if three_d else (False,)):
            folder, entry = self._entry(kind, use_3d)
            if not entry:
                continue
            file = entry["file"]
            k = self.frame(kind, use_3d, now)
            if k is not None:
                file = entry["frames"][k]
            key = (use_3d, file)
            if key not in self.sources:
                path = folder / file
                self.sources[key] = (Image.open(path).convert("RGBA"), float(entry["width"]),
                                     float(entry["height"])) if path.is_file() else None
            if self.sources[key] is not None:
                return self.sources[key]
        return None

    def render(self, kind, scale, angle, three_d=False, grow=1.0, now=0.0):
        """scale: px per unit; angle: counter-clockwise screen rotation in degrees; now: for animated pieces."""
        src = self._source(kind, three_d, now)
        if src is None:
            return None
        img, width, height = src
        size = (max(2, int(round(width * scale * grow))), max(2, int(round(height * scale * grow))))
        angle = round(angle) % 360
        key = (id(img), size, angle)
        photo = self.photos.get(key)
        if photo is None:
            if len(self.photos) > 200:
                self.photos.clear()
            out = img.resize(size, Image.LANCZOS)
            if angle:
                out = out.rotate(angle, Image.BICUBIC, expand=True)
            photo = self.photos[key] = ImageTk.PhotoImage(out)
        return photo


class Backdrop:
    """The journey map background of the game: tinted leather, and the Middle-earth map lying in the world under
    the board (BACKDROP_MAP_*), its lines darkening the leather."""

    def __init__(self, on_ready=None):
        self.key = None
        self.photo = None
        self.grain = None
        self.ink = None
        self.loaded = threading.Event()
        self.leather = None
        self.leather_size = None
        self.on_ready = on_ready
        threading.Thread(target=self._load, daemon=True).start()

    def _load(self):
        try:
            self._read_art()
        finally:
            self.loaded.set()
            if self.on_ready:
                self.on_ready()

    def _read_art(self):
        leather_path, map_path = MAP_ART_DIR / "leather.png", MAP_ART_DIR / "middle_earth.png"
        if leather_path.is_file():
            leather = np.asarray(Image.open(leather_path).convert("L"), dtype=np.float32)
            self.grain = leather / max(1.0, float(leather.mean()))
        if map_path.is_file():
            m = np.asarray(Image.open(map_path).convert("RGBA"), dtype=np.float32)
            lum, paper = m[..., :3].mean(axis=2), m[..., 3] > 0
            hi, lo = np.percentile(lum[paper], 90), np.percentile(lum[paper], 2)
            ink = np.clip((hi - lum) / max(1.0, hi - lo), 0, 1) * paper
            self.ink = Image.fromarray((ink * 255).astype(np.uint8), "L")

    def _ink_on_screen(self, w, h, cam, view_rot):
        """The map's ink resampled to the screen: output pixel -> world -> texture pixel (one affine map)."""
        cx, cy, scale = cam
        tw, th = self.ink.size
        mx, my = BACKDROP_MAP_CENTRE

        def tex_of(sx, sy):
            x, y = _rotate(-view_rot, (sx - w / 2) / scale + cx, -(sy - h / 2) / scale + cy)
            u = (x - mx) / BACKDROP_MAP_SIZE + 0.5
            v = (y - my) / BACKDROP_MAP_SIZE + 0.5
            return u * tw, (1 - v) * th

        (u0, v0), (u1, v1), (u2, v2) = tex_of(0, 0), tex_of(1, 0), tex_of(0, 1)
        data = (u1 - u0, u2 - u0, u0, v1 - v0, v2 - v0, v0)
        return self.ink.transform((w, h), Image.AFFINE, data, resample=Image.BILINEAR, fillcolor=0)

    def _leather(self, w, h):
        if self.leather_size != (w, h):
            gh, gw = self.grain.shape
            grain = np.tile(self.grain, (math.ceil(h / gh), math.ceil(w / gw)))[:h, :w]
            rgb = np.array(BACKDROP_COLOR, dtype=np.float32) * (1 + BACKDROP_GRAIN * (grain[..., None] - 1))
            self.leather = Image.fromarray(np.clip(rgb, 0, 255).astype(np.uint8), "RGB")
            self.leather_size = (w, h)
        return self.leather

    def render(self, w, h, cam, view_rot, exact=True):
        """exact=False (camera moving): the last picture is reused, rebuilding it per frame would stall the move."""
        if not self.loaded.is_set() or self.grain is None:
            return None
        key = (w, h, round(cam[0], 2), round(cam[1], 2), round(cam[2], 2), view_rot)
        if key == self.key or (not exact and self.photo is not None and self.key[:2] == (w, h)):
            return self.photo
        img = self._leather(w, h)
        if self.ink is not None:
            keep = self._ink_on_screen(w, h, cam, view_rot).point(lambda v: 255 - int(v * BACKDROP_INK))
            img = ImageChops.multiply(img, Image.merge("RGB", (keep, keep, keep)))
        self.key, self.photo = key, ImageTk.PhotoImage(img)
        return self.photo


class MapWindow:
    def __init__(self, master, events_dir, on_close=None, geometry="", single_file=None, on_fullscreen=None):
        self.top = tk.Toplevel(master) if master is not None else tk.Tk()
        self.top.title(_("Útitárs – Térkép"))
        self.top.configure(bg=BG)
        self.top.geometry(geometry or "1000x700")
        self.windowed_geometry = geometry or "1000x700"
        self.canvas = tk.Canvas(self.top, bg=BG, highlightthickness=0)
        self.canvas.pack(fill="both", expand=True)
        self.canvas.bind("<MouseWheel>", lambda e: self.set_zoom(self.zoom * (ZOOM_STEP if e.delta > 0 else 1 / ZOOM_STEP)))
        self.canvas.bind("<Button-2>", lambda e: self.set_zoom(1.0))
        self.canvas.bind("<Configure>", lambda e: self._fit_embedded())
        self.embedded = None     # HWND of the Godot 3D view shown in place of the drawing (screens.embed)
        self.on_close_cb = on_close
        self.on_fullscreen_cb = on_fullscreen
        self.monitor = None         # chosen monitor (screens.monitors() entry), None = wherever the window is
        self.covered_style = None   # window style saved while borderless full screen
        self.top.protocol("WM_DELETE_WINDOW", self.close)
        self.top.bind("<F11>", lambda e: self.set_fullscreen(not self.is_fullscreen()))
        self.top.bind("<Double-Button-1>", lambda e: self.set_fullscreen(not self.is_fullscreen()))
        self.top.bind("<Escape>", lambda e: self.set_fullscreen(False))

        self.state = MapState()
        self.art = TileArt()
        self.token_art = TokenArt()
        self.board_art = BoardArt()
        self.terrain_art = TerrainArt()
        self.battle_3d = False   # battle: the 3D boards and pieces seen from above instead of the 2D art
        self.zoom = 1.0          # on top of the fit to the board; mouse wheel, middle button resets
        self.on_zoom = None      # callback(zoom) when the wheel changes it
        self.art_ready = threading.Event()
        self.art.on_ready = self.art_ready.set
        self.single_file = Path(single_file) if single_file else None
        self.follower = None if single_file else Follower(events_dir, from_start=True)
        self.cam = None       # (x, y, scale) in view-rotated coordinates
        self.view_rot = 0
        self.rotation = "auto"  # "auto" or one of ROTATIONS
        self.drawn = None
        self.was_moving = False
        self.was_animating = False
        self.alive = True
        self.dev_mode = False   # developer view: outlines of the hidden tiles
        self.fog_on = True
        self.backdrop_on = True
        self.fog = FogLayer()
        self.backdrop = Backdrop(self.art_ready.set)
        self.images = []
        if self.single_file:
            for line in self.single_file.read_text(encoding="utf-8").splitlines():
                try:
                    self.state.on_event(json.loads(line))
                except ValueError:
                    continue
        self.poll()
        self.frame()

    def is_fullscreen(self):
        return self.covered_style is not None or bool(self.top.attributes("-fullscreen"))

    def set_fullscreen(self, on):
        """F11 / double click / Esc: full screen on the chosen monitor, else on the one the window is on."""
        if on == self.is_fullscreen():
            return
        if on:
            geo = parse_geometry(self.top.geometry())
            here = screens.containing(geo[2] + geo[0] // 2, geo[3] + geo[1] // 2) if geo else None
            self._enter_fullscreen(self.monitor or here)
        else:
            self._leave_fullscreen()
        if self.on_fullscreen_cb:
            self.on_fullscreen_cb(on)

    def _enter_fullscreen(self, monitor):
        self.windowed_geometry = self.top.geometry()
        if monitor is None or sys.platform != "win32":
            self.top.attributes("-fullscreen", True)
            return
        self.top.update_idletasks()
        area = screens.visible_area(monitor)
        self.covered_style = screens.cover(int(self.top.wm_frame(), 16), area, topmost=area is not monitor)

    def _leave_fullscreen(self):
        if self.covered_style is not None:
            screens.uncover(int(self.top.wm_frame(), 16), self.covered_style)
            self.covered_style = None
        else:
            self.top.attributes("-fullscreen", False)
        self.top.geometry(self.windowed_geometry)
        self.top.update_idletasks()

    def place(self, monitor, fullscreen):
        """Window or full screen on the given monitor (screens.monitors() entry; None = leave where it is)."""
        top = self.top
        self.monitor = monitor
        if self.is_fullscreen():
            self._leave_fullscreen()
        top.update_idletasks()
        geo = parse_geometry(top.geometry())
        if monitor and geo:
            w, h, x, y = geo
            mx, my, mw, mh = monitor["work"]
            if not (mx <= x + w // 2 < mx + mw and my <= y + h // 2 < my + mh):
                w, h = min(w, mw), min(h, mh)
                top.geometry(f"{w}x{h}+{mx + (mw - w) // 2}+{my + (mh - h) // 2}")
                top.update_idletasks()
        if fullscreen:
            geo = parse_geometry(top.geometry())
            here = screens.containing(geo[2] + geo[0] // 2, geo[3] + geo[1] // 2) if geo else None
            self._enter_fullscreen(monitor or here)
        else:
            self.windowed_geometry = top.geometry()

    def window_geometry(self):
        """Size and place of the window as it is outside full screen (what is worth saving)."""
        return self.windowed_geometry if self.is_fullscreen() else self.top.geometry()

    def embed(self, hwnd):
        """Show another window (the Godot 3D view) over the canvas; the 2D drawing pauses meanwhile."""
        self.embedded = hwnd
        self.canvas.delete("all")
        self.images = []
        self.top.update_idletasks()
        screens.embed(hwnd, self.canvas.winfo_id())

    def unembed(self):
        self.embedded = None
        self.drawn = None

    def _fit_embedded(self):
        if self.embedded and not screens.fit(self.embedded, self.canvas.winfo_id()):
            self.unembed()

    def close(self):
        self.alive = False
        geometry = self.window_geometry()
        self.top.destroy()
        if self.on_close_cb:
            self.on_close_cb(geometry)

    def poll(self):
        if not self.alive:
            return
        if self.follower is not None:
            path = self.follower.path
            events = self.follower.poll()
            if path is not None and self.follower.path != path:
                self.state.reset()
            for ev in events:
                self.state.on_event(ev)
        self.top.after(200, self.poll)

    # ---------------- drawing ----------------

    def _vr(self, p, view_rot=None):
        return _rotate(self.view_rot if view_rot is None else view_rot, p[0], p[1])

    def set_zoom(self, zoom, notify=True):
        self.zoom = min(ZOOM_MAX, max(ZOOM_MIN, zoom))
        if notify and self.on_zoom:
            self.on_zoom(self.zoom)

    def _target_camera(self, w, h, view_rot=None):
        """Camera (in view-rotated coordinates) that fits the whole adventure board into the canvas."""
        pts = [self._vr(p, view_rot) for p in self.state.board_points()]
        if not pts:
            return 0.0, 0.0, 40.0
        xs, ys = [p[0] for p in pts], [p[1] for p in pts]
        bw, bh = max(xs) - min(xs) + 2 * HEX_R, max(ys) - min(ys) + 2 * HEX_R
        scale = min((w - 2 * EDGE_PX) / bw, (h - 2 * EDGE_PX) / bh) * self.zoom
        return (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2, scale

    def _choose_view_rot(self, w, h):
        return choose_rotation(self.rotation, self.view_rot, lambda rot: self._target_camera(w, h, rot)[2])

    def frame(self):
        if not self.alive:
            return
        if self.embedded:
            self.top.after(FRAME_MS * 6, self.frame)
            return
        w, h = max(self.canvas.winfo_width(), 100), max(self.canvas.winfo_height(), 100)
        view_rot = self._choose_view_rot(w, h)
        if view_rot != self.view_rot:
            self.view_rot, self.cam = view_rot, None
        tx, ty, ts = self._target_camera(w, h)
        if self.cam is None:
            self.cam = (tx, ty, ts)
        cx, cy, cs = self.cam
        moving = abs(tx - cx) + abs(ty - cy) > 0.01 or abs(ts - cs) / ts > 0.002
        if moving:
            self.cam = (cx + (tx - cx) * CAMERA_EASE, cy + (ty - cy) * CAMERA_EASE, cs + (ts - cs) * CAMERA_EASE)
        now = time.monotonic()
        animating = any(t["born"] and now - t["born"] < FADE_S for t in self.state.tiles.values()) or \
            any(k["born"] and now - k["born"] < POP_S for k in self.state.tokens.values()) or \
            (self.fog_on and any(rise > 0 for _, _, rise in self.state.clouds(now)))
        flames = tuple(self.terrain_art.frame(t.get("kind"), self.battle_3d, now) for t in self.state.tokens.values()
                       if t.get("visible") and (t.get("kind") or "").startswith("Terrain_"))
        key = (self.state.version, w, h, self.view_rot, self.dev_mode, self.fog_on, self.backdrop_on, self.battle_3d,
               self.zoom, flames)
        fitted = self.art_ready.is_set()
        self.art_ready.clear()
        # was_animating: a slow frame can jump past the end of an animation, the final state must still be drawn
        if moving or animating or key != self.drawn or self.was_moving or self.was_animating or fitted:
            self.draw(w, h, now, exact=not moving)
            self.drawn = key
        self.was_moving = moving
        self.was_animating = animating
        self.top.after(FRAME_MS, self.frame)

    def draw(self, w, h, now, exact=True):
        c = self.canvas
        c.delete("all")
        self.images = []
        cx, cy, scale = self.cam
        ox, oy = w / 2, h / 2

        def screen(p):
            x, y = self._vr(p)
            return ox + (x - cx) * scale, oy - (y - cy) * scale

        if self.backdrop_on:
            photo = self.backdrop.render(w, h, self.cam, self.view_rot, exact)
            if photo is not None:
                c.create_image(0, 0, image=photo, anchor="nw")

        boards = self.state.boards
        for i, board in enumerate(boards):
            if not board["visible"]:
                continue
            # the surroundings of a 3D board stop where a visible neighbour board begins
            left = i > 0 and boards[i - 1]["visible"]
            right = i + 1 < len(boards) and boards[i + 1]["visible"]
            half = BOARD_SIZE / 2
            keep = (-half if left else -math.inf, half if right else math.inf)
            rendered = self.board_art.render(board["skin"], scale, self.view_rot, self.state.battle_scene, i,
                                             self.battle_3d, keep, exact)
            if rendered is not None:
                photo, dx = rendered
                sx, sy = screen((board["centre"][0] + dx, board["centre"][1]))
                c.create_image(sx, sy, image=photo, anchor="center")
                self.images.append(photo)
            else:
                sx, sy = screen(board["centre"])
                half = BOARD_SIZE * scale / 2
                c.create_rectangle(sx - half, sy - half, sx + half, sy + half, fill="#4a5a32", outline="#d8d2bc")

        for tile in self.state.tiles.values():
            if not tile.get("visible"):
                continue
            fade = min(1.0, (now - tile["born"]) / FADE_S) if tile["born"] else 1.0
            rendered = self.art.render(tile, scale, fade, exact, self.view_rot)
            if rendered is not None:
                photo, dx, dy = rendered
                sx, sy = screen(tile["pos"])
                c.create_image(sx + dx, sy + dy, image=photo, anchor="nw")
                self.images.append(photo)
            else:
                self.draw_hex_tile(tile, screen, scale, fade)

        shown = [t for t in self.state.tokens.values() if t.get("visible") and t.get("pos")]
        # terrain lies on the board, under every other token
        shown.sort(key=lambda t: not (t.get("kind") or "").startswith("Terrain_"))
        for tok in shown:
            grow = _ease_out_back((now - tok["born"]) / POP_S) if tok["born"] else 1.0
            sx, sy = screen(tok["pos"])
            if (tok.get("kind") or "").startswith("Terrain_"):
                photo = self.terrain_art.render(tok["kind"], scale, self.state.terrain_rotation(tok) + self.view_rot,
                                                self.battle_3d, max(0.0, grow), now)
                if photo is not None:
                    c.create_image(sx, sy, image=photo, anchor="center")
                    self.images.append(photo)
                    continue
            if tok.get("kind") == "Circle_Explore":
                size, angle = EXPLORE_SIZE * scale, self.state.token_angle(tok) + self.view_rot
            else:
                size, angle = HEX_R * scale * TOKEN_SIZE, 0.0
            photo = self.token_art.render(tok.get("kind"), size * max(0.0, grow), angle)
            if photo is not None:
                c.create_image(sx, sy, image=photo, anchor="center")
                self.images.append(photo)
                continue
            glyph, color = TOKENS.get(tok.get("kind"), ((tok.get("kind") or "?").replace("Circle_", "")[:1], "#cccccc"))
            tr = HEX_R * scale * 0.55 * max(0.0, grow)
            if tr < 1:
                continue
            c.create_oval(sx - tr, sy - tr, sx + tr, sy + tr, fill=color, outline="#1b1b1b", width=max(1, scale * 0.04))
            c.create_text(sx, sy, text=glyph, fill="#1b1b1b", font=("Segoe UI Symbol", max(8, int(tr * 1.1)), "bold"))

        if self.fog_on:
            clouds = []
            for centre, rot, rise in self.state.clouds(now):
                sx, sy = screen(centre)
                grow = 1 + CLOUD_RISE_GROW * rise
                clouds.append((sx, sy, CLOUD_SIZE * scale * grow, rot + self.view_rot, CLOUD_ALPHA * (1 - rise)))
            photo = self.fog.render(clouds, w, h)
            if photo is not None:
                c.create_image(0, 0, image=photo, anchor="nw")

        if self.dev_mode:
            for tile in self.state.tiles.values():
                if not tile.get("visible") and tile.get("pos"):
                    self.draw_tile_outline(tile, screen, scale)

        self.draw_header(w)

    def draw_tile_outline(self, tile, screen, scale):
        """Developer view: the outer border of a hidden tile (edges shared by two of its hexes are left out)."""
        centres, radius = MapState.hex_centres(tile)
        start = ((tile.get("rot") or 0.0) if tile.get("hexes") else 0.0) + 30.0
        corners = [(radius * math.cos(math.radians(start + 60 * k)), radius * math.sin(math.radians(start + 60 * k)))
                   for k in range(6)]
        edges = {}
        for cx, cy in centres:
            pts = [(cx + dx, cy + dy) for dx, dy in corners]
            for a, b in zip(pts, pts[1:] + pts[:1]):
                key = tuple(sorted(((round(a[0], 2), round(a[1], 2)), (round(b[0], 2), round(b[1], 2)))))
                edges.setdefault(key, [a, b, 0])[2] += 1
        width = max(1, scale * 0.04)
        for a, b, count in edges.values():
            if count == 1:
                (x0, y0), (x1, y1) = screen(a), screen(b)
                self.canvas.create_line(x0, y0, x1, y1, fill=DEV_OUTLINE, width=width, dash=(6, 4))
        if centres:
            mx = sum(p[0] for p in centres) / len(centres)
            my = sum(p[1] for p in centres) / len(centres)
            sx, sy = screen((mx, my))
            self.canvas.create_text(sx, sy, text=tile.get("code") or "", fill=DEV_OUTLINE,
                                    font=("Segoe UI", max(8, int(scale * 0.3)), "bold"))

    def draw_hex_tile(self, tile, screen, scale, fade):
        c = self.canvas
        code = tile.get("code") or ""
        base = TILE_COLORS[sum(map(ord, code)) % len(TILE_COLORS)]
        if not tile.get("explored"):
            base = _mix(base, UNEXPLORED_TINT, 0.55)
        fill = _mix(BG, base, fade)
        edge = _mix(BG, _mix(base, "#000000", 0.45), fade)
        centres, radius = MapState.hex_centres(tile)
        r = radius * scale * 0.98
        start = ((tile.get("rot") or 0.0) if tile.get("hexes") else 0.0) + 30.0 + self.view_rot
        corners = [(math.cos(math.radians(start + 60 * k)), math.sin(math.radians(start + 60 * k))) for k in range(6)]
        for p in centres:
            sx, sy = screen(p)
            pts = [v for dx, dy in corners for v in (sx + dx * r, sy - dy * r)]
            c.create_polygon(pts, fill=fill, outline=edge, width=max(1, scale * 0.04))
        if centres and scale > 18:
            mx = sum(p[0] for p in centres) / len(centres)
            my = sum(p[1] for p in centres) / len(centres)
            sx, sy = screen((mx, my))
            c.create_text(sx, sy, text=code, fill=_mix(BG, "#e9e2c8", fade * 0.55),
                          font=("Segoe UI", max(7, int(scale * 0.22))))

    def draw_header(self, w):
        c = self.canvas
        st = self.state
        title = (st.adventure or "").split("_", 1)[-1]
        parts = [title] if title else []
        if st.round:
            parts.append(_("{n}. kör").format(n=st.round))
        if st.phase:
            parts.append(PHASES.get(st.phase, st.phase))
        self._text(14, 16, "  ·  ".join(parts), "#e9e2c8", ("Segoe UI", 13, "bold"))
        if st.threat is not None and st.threat_max:
            bw = min(320, w * 0.35)
            x0, y0 = w - bw - 14, 8
            frac = max(0.0, min(1.0, st.threat / float(st.threat_max)))
            c.create_rectangle(x0, y0, x0 + bw, y0 + 16, outline="#6b5a3a", fill="#2a2418")
            c.create_rectangle(x0, y0, x0 + bw * frac, y0 + 16, outline="", fill=_mix("#c9a227", "#b0302a", frac))
            self._text(x0 - 8, y0 + 8, _("Fenyegetés {value}/{max}").format(value=st.threat, max=st.threat_max), "#e9e2c8", ("Segoe UI", 10), "e")
        y = 44
        for enemy in st.enemies.values():
            health = enemy.get("health")
            hp = health[0] if isinstance(health, list) and health else health
            self._text(14, y, _("☠ {name}  ({hp} él.)").format(name=enemy.get("name"), hp=hp), "#e8a39a", ("Segoe UI", 10))
            y += 18

    def _text(self, x, y, text, fill, font, anchor="w"):
        """Header text drawn over the map: a dark halo keeps it readable on the tile art."""
        for dx, dy in ((-1, -1), (1, -1), (-1, 1), (1, 1), (0, 2)):
            self.canvas.create_text(x + dx, y + dy, anchor=anchor, text=text, fill="#000000", font=font)
        self.canvas.create_text(x, y, anchor=anchor, text=text, fill=fill, font=font)


def main():
    s = Settings.load()
    ap = argparse.ArgumentParser()
    ap.add_argument("--events-dir", default=s.events_dir)
    ap.add_argument("--file", help="draw a recorded events file instead of following the game")
    ap.add_argument("--dev", action="store_true", default=s.dev_mode, help="outline the hidden tiles too")
    ap.add_argument("--battle-3d", action=argparse.BooleanOptionalAction, default=s.map_battle_3d,
                    help="battle map from the 3D boards and pieces seen from above")
    args = ap.parse_args()
    win = MapWindow(None, args.events_dir, single_file=args.file, geometry=s.map_geometry)
    win.dev_mode = args.dev
    win.rotation = s.map_rotation
    win.fog_on, win.backdrop_on = s.map_fog, s.map_backdrop
    win.battle_3d = args.battle_3d
    win.set_zoom(s.map_zoom, notify=False)
    win.top.after(100, lambda: win.place(screens.find(s.map_monitor), s.map_fullscreen))
    win.top.mainloop()


if __name__ == "__main__":
    main()
