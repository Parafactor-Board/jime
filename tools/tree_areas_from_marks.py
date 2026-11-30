"""Fa-területek a lapkép kézi bejelöléséből (piros körvonalak egy képernyőképen) -> data/tiles/trees/<kód>.png.

    python tools/tree_areas_from_marks.py 400A jelolt.png [--preview]

A képernyőképet a lapkép (data/tiles/Tile<kód>.png) befoglaló téglalapjára illeszti (egyszínű háttér kell),
a piros (zárt) körvonalakat kitölti. Kimenet a lapkép pixeleiben: R = fa-terület, G = fenyő-terület
(keskeny, álló jelölés: oldalarány >= --conifer-aspect). A 3D nézet (tile_builder) ezt használja a
lombmaszk helyett, ha létezik. --preview: downloads/anim_test/trees_<kód>.png ellenőrzőkép.
"""
from __future__ import annotations

import argparse
import sys
from collections import deque
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parent.parent
TILES = ROOT / "data" / "tiles"
OUT_DIR = TILES / "trees"
PREVIEW = ROOT / "downloads" / "anim_test"


def red_mask(rgb: np.ndarray) -> np.ndarray:
    r, g, b = (rgb[..., i].astype(int) for i in range(3))
    return (r > 150) & (r - g > 80) & (r - b > 80)


def bbox(mask: np.ndarray) -> tuple[int, int, int, int]:
    ys, xs = np.nonzero(mask)
    return xs.min(), ys.min(), xs.max() + 1, ys.max() + 1


def register(shot: np.ndarray, red: np.ndarray, tile_alpha: np.ndarray) -> tuple[float, float, float]:
    """-> (s, ox, oy): tile_px = (shot_px - (ox, oy)) / s."""
    bg = np.median(shot[:8, :, :].reshape(-1, 3), axis=0)
    content = (np.abs(shot.astype(int) - bg).sum(2) > 40) & ~red
    content[: int(shot.shape[0] * 0.02)] = False
    content[int(shot.shape[0] * 0.97):] = False
    sx0, sy0, sx1, sy1 = bbox(content)
    tx0, ty0, tx1, ty1 = bbox(tile_alpha > 128)
    s = ((sx1 - sx0) / (tx1 - tx0) + (sy1 - sy0) / (ty1 - ty0)) / 2
    return s, sx0 - tx0 * s, sy0 - ty0 * s


def fill_closed(red: np.ndarray) -> np.ndarray:
    """A piros vonalak és az általuk bezárt terület (a széltől el nem érhető rész)."""
    img = Image.fromarray(red.astype(np.uint8) * 255).filter(ImageFilter.MaxFilter(9))
    lines = np.asarray(img) > 127
    canvas = Image.fromarray(np.where(lines, 255, 0).astype(np.uint8))
    padded = Image.new("L", (canvas.width + 2, canvas.height + 2), 0)
    padded.paste(canvas, (1, 1))
    ImageDraw.floodfill(padded, (0, 0), 128)
    outside = np.asarray(padded)[1:-1, 1:-1] == 128
    return ~outside


def components(mask: np.ndarray) -> list[np.ndarray]:
    h, w = mask.shape
    seen = np.zeros_like(mask, bool)
    out = []
    for y0, x0 in zip(*np.nonzero(mask)):
        if seen[y0, x0]:
            continue
        pts = []
        q = deque([(y0, x0)])
        seen[y0, x0] = True
        while q:
            y, x = q.popleft()
            pts.append((y, x))
            for dy, dx in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                ny, nx = y + dy, x + dx
                if 0 <= ny < h and 0 <= nx < w and mask[ny, nx] and not seen[ny, nx]:
                    seen[ny, nx] = True
                    q.append((ny, nx))
        out.append(np.array(pts))
    return out


def aspect(pts: np.ndarray) -> tuple[float, float]:
    """-> (hosszú/rövid tengely aránya, a hosszú tengely függőlegessége 0..1)."""
    c = np.cov(pts.T.astype(float))
    vals, vecs = np.linalg.eigh(c)
    ratio = float(np.sqrt(max(vals[1], 1e-9) / max(vals[0], 1e-9)))
    return ratio, float(abs(vecs[0, 1]))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("code")
    ap.add_argument("marked")
    ap.add_argument("--conifer-aspect", type=float, default=1.6)
    ap.add_argument("--conifer-max-area", type=float, default=0.004, help="a lapkép területének hányada")
    ap.add_argument("--preview", action="store_true")
    args = ap.parse_args()

    tile = Image.open(TILES / f"Tile{args.code}.png").convert("RGBA")
    shot = np.asarray(Image.open(args.marked).convert("RGB"))
    red = red_mask(shot)
    s, ox, oy = register(shot, red, np.asarray(tile)[..., 3])
    print(f"illesztés: méretarány {s:.4f}, eltolás ({ox:.1f}, {oy:.1f})")

    filled = fill_closed(red)
    small = Image.fromarray(filled.astype(np.uint8) * 255).resize(
        (filled.shape[1] // 2, filled.shape[0] // 2), Image.NEAREST)
    comps = components(np.asarray(small) > 127)
    conifer_small = np.zeros((small.height, small.width), bool)
    tile_area = tile.width * tile.height * (s / 2) ** 2
    for pts in comps:
        ratio, vertical = aspect(pts)
        if ratio >= args.conifer_aspect and vertical > 0.7 and len(pts) < args.conifer_max_area * tile_area:
            conifer_small[pts[:, 0], pts[:, 1]] = True
    print(f"{len(comps)} jelölt terület, ebből fenyő: "
          f"{sum(1 for p in comps if conifer_small[p[0, 0], p[0, 1]])}")

    def to_tile(mask_shot: Image.Image) -> np.ndarray:
        # shot = s * tile + o  ->  affine az inverzzel
        img = mask_shot.transform(tile.size, Image.AFFINE, (s, 0, ox, 0, s, oy), Image.BILINEAR)
        return np.asarray(img.filter(ImageFilter.GaussianBlur(3)))

    area = to_tile(Image.fromarray(filled.astype(np.uint8) * 255))
    con = to_tile(Image.fromarray(conifer_small.astype(np.uint8) * 255).resize(
        (filled.shape[1], filled.shape[0]), Image.NEAREST))
    alpha = np.asarray(tile)[..., 3]
    area = np.where(alpha > 0, area, 0)
    out = np.stack([area, con, np.zeros_like(area), np.full_like(area, 255)], -1).astype(np.uint8)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    Image.fromarray(out, "RGBA").save(OUT_DIR / f"{args.code}.png")
    print(f"-> {(OUT_DIR / f'{args.code}.png').relative_to(ROOT)}  (fa-terület: {(area > 127).mean() * 100:.1f}%)")

    if args.preview:
        prev = np.asarray(tile.convert("RGB")).astype(float)
        a = (area[..., None] / 255.0) * 0.45
        c = (con[..., None] / 255.0)
        tint = np.where(c > 0.5, [40, 120, 255], [255, 40, 40])
        prev = prev * (1 - a) + tint * a
        PREVIEW.mkdir(parents=True, exist_ok=True)
        Image.fromarray(prev.clip(0, 255).astype(np.uint8)).save(PREVIEW / f"trees_{args.code}.png")
    return 0


if __name__ == "__main__":
    sys.exit(main())
