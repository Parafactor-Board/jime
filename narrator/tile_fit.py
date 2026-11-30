"""Fits a tile's art onto its hexes: the bridge knows the hex centres (tile-local), the texture only its pixels.

Searches rotation (30° steps), mirroring, scale and offset so the drawn hexes match the texture's alpha mask
best; results are cached per tile code in data/tiles/fit.json.

    python tile_fit.py events_X.jsonl     # fits every tile of a recorded game and writes check images
"""

import json
import math
import sys
import threading
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

TILES_DIR = Path(__file__).resolve().parent.parent / "data" / "tiles"
FIT_FILE = TILES_DIR / "fit.json"
HEX_R = 1.0189          # pointy-top hex corner radius, game units (neighbour distance 1.7648)
WORK = 256              # mask resolution used for the search
MIN_SCORE = 0.75

NODES_FILE = TILES_DIR / "explore_nodes.json"

_lock = threading.Lock()
_cache = None
_nodes = None


def hex_polygon(cx, cy, r, start_deg):
    return [(cx + r * math.cos(math.radians(start_deg + 60 * k)), cy + r * math.sin(math.radians(start_deg + 60 * k)))
            for k in range(6)]


def _transform(points, theta, flip, s, tx, ty):
    """local (x, y up) -> image pixels (X right, Y down)."""
    c, si = math.cos(theta), math.sin(theta)
    out = []
    for x, y in points:
        rx, ry = c * x - si * y, si * x + c * y
        out.append((tx + s * rx, ty + s * (ry if flip else -ry)))
    return out


def _hex_mask(hexes, theta, flip, s, tx, ty, size):
    img = Image.new("L", (size, size), 0)
    draw = ImageDraw.Draw(img)
    for X, Y in _transform(hexes, theta, flip, s, tx, ty):
        start = math.degrees(-theta if not flip else theta) + 30
        draw.polygon(hex_polygon(X, Y, HEX_R * s, start), fill=255)
    return np.asarray(img) > 127


def _score(mask, hexes, params):
    pred = _hex_mask(hexes, *params, mask.shape[0])
    inter = np.logical_and(mask, pred).sum()
    union = np.logical_or(mask, pred).sum()
    return inter / union if union else 0.0


def _refine(mask, hexes, sc, params):
    theta, flip, s, tx, ty = params
    for step_t, step_s in ((4.0, 0.04), (2.0, 0.02), (1.0, 0.01), (0.5, 0.005)):
        improved = True
        while improved:
            improved = False
            for ds, dx, dy in ((step_s, 0, 0), (-step_s, 0, 0), (0, step_t, 0), (0, -step_t, 0), (0, 0, step_t), (0, 0, -step_t)):
                cand = (theta, flip, s * (1 + ds), tx + dx, ty + dy)
                c_sc = _score(mask, hexes, cand)
                if c_sc > sc + 1e-4:
                    sc, (theta, flip, s, tx, ty), improved = c_sc, cand, True
    return sc, (theta, flip, s, tx, ty)


def _compass_likeness(rgb, params, point):
    """The compass square is bright and colourless; high value = the point lands on it."""
    (X, Y), = _transform([point], *params)
    r = max(2, int(0.3 * params[2]))
    x0, y0 = int(X) - r, int(Y) - r
    if x0 < 0 or y0 < 0 or x0 + 2 * r >= rgb.shape[1] or y0 + 2 * r >= rgb.shape[0]:
        return 0.0
    win = rgb[y0:y0 + 2 * r, x0:x0 + 2 * r].astype(float) / 255
    brightness = win.mean()
    saturation = (win.max(axis=2) - win.min(axis=2)).mean()
    return brightness * (1 - 2 * saturation)


def fit(texture_path, hexes, explore=None):
    """-> dict(theta, flip, s, tx, ty, score, w, h) in full texture pixels, or None.

    explore: tile-local ExploreNode position; picks between equally good rotations of symmetric shapes.
    """
    src = Image.open(texture_path)
    w, h = src.size
    rgba = src.convert("RGBA").resize((WORK, WORK), Image.BILINEAR)
    alpha = rgba.getchannel("A")
    rgb = np.asarray(rgba.convert("RGB"))
    mask = np.asarray(alpha) > 127
    area = mask.sum()
    if not area or not hexes:
        return None
    hex_area = 1.5 * math.sqrt(3) * HEX_R ** 2
    s0 = math.sqrt(area / (len(hexes) * hex_area))
    ys, xs = np.nonzero(mask)
    mx, my = xs.mean(), ys.mean()
    hx = sum(p[0] for p in hexes) / len(hexes)
    hy = sum(p[1] for p in hexes) / len(hexes)

    coarse = []
    for k in range(12):
        theta = math.radians(30 * k)
        (cx, cy), = _transform([(hx, hy)], theta, False, s0, 0, 0)
        params = (theta, False, s0, mx - cx, my - cy)
        coarse.append((_score(mask, hexes, params), params))
    top = max(c[0] for c in coarse)
    refined = [_refine(mask, hexes, sc, params) for sc, params in coarse if sc >= top - 0.05]
    best_sc = max(r[0] for r in refined)
    good = [r for r in refined if r[0] >= best_sc - 0.015]
    if explore is not None and len(good) > 1:
        sc, (theta, flip, s, tx, ty) = max(good, key=lambda r: _compass_likeness(rgb, r[1], explore))
    else:
        sc, (theta, flip, s, tx, ty) = max(good, key=lambda r: r[0])
    k = w / WORK
    return {"theta": theta, "flip": flip, "s": s * k, "tx": tx * k, "ty": ty * k, "score": round(float(sc), 3),
            "w": w, "h": h, "hexes": len(hexes), "alternatives": len(good)}


def explore_node(code):
    global _nodes
    if _nodes is None:
        _nodes = json.loads(NODES_FILE.read_text(encoding="utf-8")) if NODES_FILE.is_file() else {}
    return _nodes.get(code)


def uv_affine_from_fit(f):
    """Same form as the bridge UV fit: local = A @ (u, v) + t, with u = X/w, v = 1 - Y/h."""
    c, si = math.cos(f["theta"]), math.sin(f["theta"])
    rot = np.array([[c, -si], [si, c]])
    flip = np.eye(2) if f["flip"] else np.diag([1.0, -1.0])  # same convention as _transform
    m = f["s"] * flip @ rot                       # local -> pixel (linear part)
    m_inv = np.linalg.inv(m)
    to_px = np.array([[f["w"], 0.0], [0.0, -f["h"]]])
    a = m_inv @ to_px
    t = m_inv @ (np.array([0.0, f["h"]]) - np.array([f["tx"], f["ty"]]))
    return a, t


def _load():
    global _cache
    if _cache is None:
        _cache = json.loads(FIT_FILE.read_text(encoding="utf-8")) if FIT_FILE.is_file() else {}
    return _cache


def get_fit(texture_name, hexes):
    """Cached fit for a texture (None if the art is missing or nothing matches well enough)."""
    with _lock:
        cache = _load()
        hit = cache.get(texture_name)
        if hit is not None and hit.get("hexes") == len(hexes):
            return hit if hit.get("score", 0) >= MIN_SCORE else None
    path = TILES_DIR / f"{texture_name}.png"
    if not path.is_file() or not hexes:
        return None
    code = texture_name[4:] if texture_name.startswith("Tile") else texture_name
    result = fit(path, hexes, explore_node(code)) or {"score": 0, "hexes": len(hexes)}
    with _lock:
        cache = _load()
        cache[texture_name] = result
        tmp = FIT_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(cache, indent=1), encoding="utf-8")
        tmp.replace(FIT_FILE)
    return result if result.get("score", 0) >= MIN_SCORE else None


def check_image(texture_name, hexes, f, out):
    img = Image.open(TILES_DIR / f"{texture_name}.png").convert("RGBA")
    draw = ImageDraw.Draw(img)
    start = math.degrees(-f["theta"] if not f["flip"] else f["theta"]) + 30
    for X, Y in _transform(hexes, f["theta"], f["flip"], f["s"], f["tx"], f["ty"]):
        draw.polygon(hex_polygon(X, Y, HEX_R * f["s"], start), outline=(255, 0, 0, 255))
    node = explore_node(texture_name[4:])
    if node:
        (X, Y), = _transform([node], f["theta"], f["flip"], f["s"], f["tx"], f["ty"])
        draw.ellipse((X - 14, Y - 14, X + 14, Y + 14), fill=(0, 90, 255, 255))
    img.thumbnail((400, 400))
    img.save(out)


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    tiles = {}
    for line in open(sys.argv[1], encoding="utf-8"):
        ev = json.loads(line)
        if ev.get("type") == "tile" and ev.get("hexes"):
            tiles[ev["code"]] = ev["hexes"]
    out_dir = Path(__file__).resolve().parent.parent / "downloads" / "fitcheck"
    out_dir.mkdir(parents=True, exist_ok=True)
    for code, hexes in sorted(tiles.items()):
        name = f"Tile{code}"
        f = get_fit(name, hexes)
        raw = _load().get(name, {})
        print(f"{code}: {len(hexes)} hatszog, egyezes {raw.get('score')}, s={raw.get('s', 0):.1f}px/egyseg, "
              f"forgatas {math.degrees(raw.get('theta', 0)):.0f}, egyforma jo forgatasok {raw.get('alternatives')}")
        if raw.get("score"):
            check_image(name, hexes, raw, out_dir / f"{code}.png")


if __name__ == "__main__":
    main()
