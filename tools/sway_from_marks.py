"""Ringó lombok kézi bejelölése egy videó-képkockán vagy képernyőképen -> data/tiles/sway/<kód>.png.

    python tools/sway_from_marks.py 103A jelolt.png [--preview] [--dark]

A képernyőképen a lapot a lapkép egészével illeszti (mintaillesztés több méretarányban, a 3D nézet
döntése miatt külön függőleges aránnyal), a piros zárt körvonalakat kitölti és a lapkép pixeleibe viszi.
--dark: a vonalak a sötét lomb és a világosabb rész határát követik (nem kell zártnak lenniük); a
határ fényességét a vonalak mentén méri, és a vonalakhoz érő, ennél sötétebb foltokat is ringatja.
A tools/height.py --relief ezeken a területeken mindenképp ringatja a lombot (a dombormű G csatornája).
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter

sys.path.insert(0, str(Path(__file__).resolve().parent))
from tile_marks import _components, _gray, _Prepared  # noqa: E402
from tree_areas_from_marks import fill_closed, red_mask  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
TILES = ROOT / "data" / "tiles"
OUT = TILES / "sway"
PREVIEW = ROOT / "downloads" / "anim_test"


def register(shot: Image.Image, tile: Image.Image, red: np.ndarray) -> tuple[float, float, float, float, float]:
    """-> (sx, sy, ox, oy, pontszám): shot_px = (tile_px - bbox0) * (sx, sy) + (ox, oy)."""
    work = 2
    g = _gray(shot.convert("RGBA"))
    g[red] = g[~red].mean()
    g = np.asarray(Image.fromarray(g).resize((shot.width // work, shot.height // work), Image.BOX), np.float32)
    prep = _Prepared(g)
    box = tile.getchannel("A").point(lambda v: 255 if v > 128 else 0).getbbox()
    crop = tile.crop(box)
    best = (-2.0, 0, 0, 0, 0)
    fit = min(shot.width / crop.width, shot.height / crop.height)
    for s in np.arange(0.4, fit * 1.02, 0.01):
        for k in (0.9, 0.94, 0.97, 1.0):
            w, h = int(crop.width * s / work), int(crop.height * s * k / work)
            if w >= g.shape[1] or h >= g.shape[0] or w < 20 or h < 20:
                continue
            t = _gray(crop.resize((w, h), Image.LANCZOS))
            m = (np.asarray(crop.getchannel("A").resize((w, h))) > 200).astype(np.float32)
            sc = prep.ncc(t, m)
            y, x = np.unravel_index(np.argmax(sc), sc.shape)
            if sc[y, x] > best[0]:
                best = (float(sc[y, x]), s, s * k, x * work, y * work)
    score, sx, sy, ox, oy = best
    return sx, sy, ox - box[0] * sx, oy - box[1] * sy, score


def dark_side(tile: Image.Image, lines: np.ndarray, blur: float = 10) -> np.ndarray:
    """A vonalak menti medián fényességnél sötétebb, vonalhoz érő foltok (lapkép pixeleiben)."""
    alpha = np.asarray(tile.getchannel("A")) > 128
    lum = np.asarray(tile.convert("L").filter(ImageFilter.GaussianBlur(blur)), np.float32)
    limit = np.median(lum[lines & alpha])
    dark = (lum < limit) & alpha
    work = 2
    small = dark[::work, ::work]
    near = np.asarray(Image.fromarray(lines.astype(np.uint8) * 255)
                      .filter(ImageFilter.MaxFilter(9)))[::work, ::work] > 0
    keep = np.zeros_like(small)
    for pts in _components(small):
        if near[pts[:, 0], pts[:, 1]].any():
            keep[pts[:, 0], pts[:, 1]] = True
    keep = np.asarray(Image.fromarray(keep.astype(np.uint8) * 255).resize(tile.size, Image.NEAREST)) > 0
    print(f"  sötét oldal: határ fényesség {limit:.0f}, {(keep & dark)[alpha].mean() * 100:.0f}% a lapból")
    return keep & dark


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("code")
    ap.add_argument("marked")
    ap.add_argument("--preview", action="store_true")
    ap.add_argument("--dark", action="store_true", help="a vonalak sötét oldala is ring (nyitott vonalakhoz)")
    args = ap.parse_args()
    tile = Image.open(TILES / f"Tile{args.code}.png").convert("RGBA")
    shot = Image.open(args.marked).convert("RGB")
    red = red_mask(np.asarray(shot))
    sx, sy, ox, oy, score = register(shot, tile, red)
    print(f"illesztés: arány {sx:.3f} × {sy:.3f}, eltolás ({ox:.0f}, {oy:.0f}), egyezés {score:.2f}")
    filled = fill_closed(red) & ~np.asarray(Image.fromarray(red.astype(np.uint8) * 255)
                                            .filter(ImageFilter.MaxFilter(3)), bool)
    filled |= fill_closed(red)
    area = Image.fromarray(filled.astype(np.uint8) * 255).transform(
        tile.size, Image.AFFINE, (sx, 0, ox, 0, sy, oy), Image.BILINEAR)
    if args.dark:
        lines = np.asarray(Image.fromarray(red.astype(np.uint8) * 255).transform(
            tile.size, Image.AFFINE, (sx, 0, ox, 0, sy, oy), Image.BILINEAR)) > 60
        area = Image.fromarray(dark_side(tile, lines).astype(np.uint8) * 255)
    area = np.asarray(area.filter(ImageFilter.GaussianBlur(2)))
    area = np.where(np.asarray(tile.getchannel("A")) > 0, area, 0).astype(np.uint8)
    OUT.mkdir(parents=True, exist_ok=True)
    dest = OUT / f"{args.code}.png"
    Image.fromarray(area, "L").save(dest)
    print(f"-> {dest.relative_to(ROOT)} (ringó terület: {(area > 127).mean() * 100:.1f}%)")
    if args.preview:
        prev = np.asarray(tile.convert("RGB")).astype(float)
        a = area[..., None] / 255.0 * 0.5
        prev = prev * (1 - a) + np.array([255, 40, 40]) * a
        p = PREVIEW / f"sway_{args.code}.png"
        Image.fromarray(prev.clip(0, 255).astype(np.uint8)).save(p)
        print(f"  ellenőrző kép: {p}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
