"""Egylapos 3D layout egy lapképből, játéknapló nélkül.

A hatszögrácsot a lapkép alfa-maszkjára illeszti (narrator/tile_fit.py), az origót az iránytű és a lap
ExploreNode pontja (data/tiles/explore_nodes.json) rögzíti, így a hatszögek a bővítmény lap-lokális
koordinátáiban vannak. A forgatás úgy áll, hogy a kalibrált nézetben a lap a lapképpel egyező irányban látszik.

    python tools/layout_from_image.py 403B [--out data/3d/layout_403B.json]
"""

import argparse
import json
import math
import sys
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "narrator"))

import tile_fit  # noqa: E402
from map_export import validate_layout, write_layout  # noqa: E402

SCALE = 102.0           # px / egység 1024 px-es lapképen (a tile_fit illesztések átlaga)
NEIGHBOUR = 1.7648
IMAGE_X_WORLD_DEG = 150.0   # a 400A lapkép X tengelyének iránya a világban (rotation 120 + 30)


def compass_px(rgb: np.ndarray, mask: np.ndarray, win: int = 90) -> tuple[float, float]:
    f = rgb.astype(float) / 255
    score = f.mean(2) * (1 - 2 * (f.max(2) - f.min(2)))
    score[~mask] = -1
    ii = np.pad(score, ((1, 0), (1, 0))).cumsum(0).cumsum(1)
    s = ii[win:, win:] - ii[:-win, win:] - ii[win:, :-win] + ii[:-win, :-win]
    y, x = np.unravel_index(np.argmax(s), s.shape)
    return x + win / 2, y + win / 2


def lattice(radius: int = 8) -> list[tuple[float, float]]:
    return [(NEIGHBOUR * (i + j / 2), NEIGHBOUR * math.sqrt(3) / 2 * j)
            for i in range(-radius, radius + 1) for j in range(-radius, radius + 1)]


def build(code: str) -> tuple[dict, dict]:
    path = tile_fit.TILES_DIR / f"Tile{code}.png"
    src = Image.open(path).convert("RGBA")
    w, h = src.size
    mask = np.asarray(src.getchannel("A")) > 127
    rgb = np.asarray(src.convert("RGB"))
    explore = tile_fit.explore_node(code)
    if explore is None:
        raise SystemExit(f"{code}: nincs ExploreNode pont a {tile_fit.NODES_FILE} fájlban")
    cx, cy = compass_px(rgb, mask)
    s = SCALE * w / 1024
    k = tile_fit.WORK / w
    small = np.asarray(src.getchannel("A").resize((tile_fit.WORK, tile_fit.WORK), Image.BILINEAR)) > 127
    best = None
    for step in range(12):
        theta = math.radians(30 * step)
        (ex, ey), = tile_fit._transform([explore], theta, False, s, 0, 0)
        tx, ty = cx - ex, cy - ey
        pts = tile_fit._transform(lattice(), theta, False, s, tx, ty)
        hexes = []
        for (lx, ly), (X, Y) in zip(lattice(), pts):
            xi, yi = int(round(X)), int(round(Y))
            r = int(0.6 * tile_fit.HEX_R * s)
            if r <= xi < w - r and r <= yi < h - r and mask[yi - r:yi + r, xi - r:xi + r].mean() > 0.8:
                hexes.append([round(lx, 4), round(ly, 4)])
        if not hexes:
            continue
        sc = tile_fit._score(small, hexes, (theta, False, s * k, tx * k, ty * k))
        if best is None or sc > best[0]:
            best = (sc, theta, tx, ty, hexes)
    sc, theta, tx, ty, hexes = best
    fit = {"theta": theta, "flip": False, "s": s, "tx": tx, "ty": ty, "score": round(float(sc), 3),
           "w": w, "h": h, "hexes": len(hexes)}
    a, t = tile_fit.uv_affine_from_fit(fit)
    image_x_local = math.degrees(math.atan2(a[1][0], a[0][0]))
    tile = {
        "id": 0, "code": code, "texture": f"Tile{code}", "x": 0.0, "y": 0.0,
        "rotation_deg": round((IMAGE_X_WORLD_DEG - image_x_local) % 360, 3),
        "visible": True, "explored": True, "order": 1,
        "hexes": hexes, "spaces": [],
        "uv": {"source": "image", "a": a.tolist(), "t": t.tolist()},
    }
    layout = {
        "version": 1, "units": "jime_world",
        "axes": "x jobbra, y fel; world = (x, y) + R(rotation_deg) * hex_local",
        "hex": {"corner_radius": tile_fit.HEX_R, "neighbour_distance": NEIGHBOUR, "orientation": "pointy_top_local"},
        "uv_convention": "local = a * (u, v) + t; u = px / w, v = 1 - py / h",
        "source": {"image": str(path), "compass_px": [round(float(cx), 1), round(float(cy), 1)]},
        "tiles": [tile],
    }
    return layout, fit


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("code")
    ap.add_argument("--out")
    args = ap.parse_args()
    layout, fit = build(args.code)
    errors = validate_layout(layout)
    if errors:
        raise SystemExit("\n".join(errors))
    out = Path(args.out) if args.out else ROOT / "data" / "3d" / f"layout_{args.code}.json"
    write_layout(layout, out)
    check = ROOT / "downloads" / "fitcheck"
    check.mkdir(parents=True, exist_ok=True)
    tile_fit.check_image(f"Tile{args.code}", layout["tiles"][0]["hexes"], fit, check / f"{args.code}.png")
    print(f"{args.code}: {fit['hexes']} hatszög, egyezés {fit['score']}, forgatás "
          f"{math.degrees(fit['theta']):.0f}°, iránytű {layout['source']['compass_px']} -> {out}")
    print(f"  ellenőrző kép: {check / (args.code + '.png')}")


if __name__ == "__main__":
    main()
