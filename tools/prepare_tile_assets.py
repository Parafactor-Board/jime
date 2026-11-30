"""A 3D nézet lapassetjeinek előkészítése (jime3d/).

    python tools/prepare_tile_assets.py 400A [--force]

- data/tiles/masks_auto/<kód>.png: automatikus víz/lomb tipp (R = víz, G = lomb). A Godot ezt csak akkor
  használja, ha nincs kézi maszk (data/tiles/masks/<kód>.png, tools/mask_editor.py).
- data/tiles/height/<kód>.png: magasság a data/tiles/height_sketch/<kód>.json vázlatból (128 = sík).
  Kézzel festett (nem teljesen sík) magasságtérképet csak --force mellett ír felül.

A vázlat kézi, szabályalapú leírás a lapkép pixelkoordinátáiban (1024×1024), NEM a kép világosságából becsült:
    {"peaks":   [{"at": [x, y], "radius": px, "height": -1..1}],
     "valleys": [{"path": [[x, y], ...], "width": px, "depth": 0..1}]}
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).parent))
from make_anim_test import HEIGHTS, TILES, masks  # noqa: E402

AUTO_MASKS = TILES / "masks_auto"
SKETCHES = TILES / "height_sketch"


def _segment_distance(px, py, a, b):
    ax, ay = a
    bx, by = b
    dx, dy = bx - ax, by - ay
    t = np.clip(((px - ax) * dx + (py - ay) * dy) / max(dx * dx + dy * dy, 1e-9), 0, 1)
    return np.hypot(px - (ax + t * dx), py - (ay + t * dy))


def render_sketch(sketch: dict, size: tuple[int, int]) -> np.ndarray:
    w, h = size
    py, px = np.mgrid[0:h, 0:w].astype(np.float32)
    height = np.zeros((h, w), np.float32)
    for p in sketch.get("peaks", []):
        (x, y), r = p["at"], p["radius"]
        height += p.get("height", 1.0) * np.exp(-((px - x) ** 2 + (py - y) ** 2) / (2 * (r / 2) ** 2))
    for v in sketch.get("valleys", []):
        path = v["path"]
        d = np.full((h, w), np.inf, np.float32)
        for a, b in zip(path, path[1:]):
            d = np.minimum(d, _segment_distance(px, py, a, b))
        height -= v.get("depth", 1.0) * np.exp(-d ** 2 / (2 * (v["width"] / 2) ** 2))
    return np.clip(128 + 127 * height, 0, 255).astype(np.uint8)


def prepare(code: str, force: bool = False) -> None:
    img = Image.open(TILES / f"Tile{code}.png").convert("RGBA")
    water, foliage = masks(img)
    out = np.zeros((img.height, img.width, 3), np.uint8)
    out[..., 0], out[..., 1] = water, foliage
    AUTO_MASKS.mkdir(parents=True, exist_ok=True)
    Image.fromarray(out, "RGB").save(AUTO_MASKS / f"{code}.png", optimize=True)
    print(f"{code}: automatikus maszk -> {AUTO_MASKS / f'{code}.png'}")

    sketch_file = SKETCHES / f"{code}.json"
    height_file = HEIGHTS / f"{code}.png"
    if not sketch_file.is_file():
        print(f"{code}: nincs magasságvázlat ({sketch_file}); a terep sík marad")
        return
    painted = height_file.is_file() and np.ptp(np.asarray(Image.open(height_file).convert("L"))) > 0
    if painted and not force:
        print(f"{code}: a magasságtérkép már létezik, nem írom felül (--force): {height_file}")
        return
    sketch = json.loads(sketch_file.read_text(encoding="utf-8"))
    HEIGHTS.mkdir(parents=True, exist_ok=True)
    Image.fromarray(render_sketch(sketch, img.size), "L").save(height_file, optimize=True)
    print(f"{code}: magasság a vázlatból -> {height_file}")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("codes", nargs="+")
    ap.add_argument("--force", action="store_true")
    args = ap.parse_args()
    for code in args.codes:
        prepare(code, args.force)


if __name__ == "__main__":
    main()
