"""Anyagtérkép a procedurális 3D laphoz (jime3d, tile.json "style": "procedural").

    python tools/make_material_map.py 400A [--preview]

Kimenet: data/tiles/material/<kód>.png, RGBA = fű, föld, szikla, út (0..255 súly). A lapképből csak az
elrendezést olvassa ki (mi hol van); a 3D nézet saját anyagokkal rajzol, a lapképet nem jeleníti meg.
Az út maszk a világos, keskeny vonalak (utak és fehér mezőhatárok); a világos foltok (szikla, híd,
iránytű) szikla. A víz és a lomb a meglévő maszkból jön (data/tiles/masks, masks_auto).
--preview: downloads/anim_test/material_<kód>.png színes ellenőrzőkép.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter

sys.path.insert(0, str(Path(__file__).parent))
from make_anim_test import OUT, TILES, tile_masks  # noqa: E402

MATERIAL = TILES / "material"


def _open(mask: np.ndarray, size: int) -> np.ndarray:
    img = Image.fromarray(mask.astype(np.uint8) * 255)
    return np.asarray(img.filter(ImageFilter.MinFilter(size)).filter(ImageFilter.MaxFilter(size))) > 127


def _soft(mask: np.ndarray, radius: float) -> np.ndarray:
    img = Image.fromarray(mask.astype(np.uint8) * 255).filter(ImageFilter.GaussianBlur(radius))
    return np.asarray(img).astype(np.float32) / 255.0


def material_map(img: Image.Image, foliage: np.ndarray) -> np.ndarray:
    """foliage: a lombmaszk (0..255); az erdő alja nem föld, oda fák kerülnek."""
    hsv = np.asarray(img.convert("RGB").convert("HSV"), dtype=np.float32) / 255.0
    h, s, v = hsv[..., 0] * 360, hsv[..., 1], hsv[..., 2]
    inside = np.asarray(img.getchannel("A")) > 127
    light = (v > 0.62) & (s < 0.28) & inside
    blobs = _open(light, 11)
    path = light & ~blobs
    rock = _open(blobs, 5)
    dirt = (h > 15) & (h < 48) & (s > 0.3) & (v > 0.18) & (v < 0.62) & inside & ~light & (foliage < 128)
    grass = (h >= 48) & (h < 110) & (s > 0.35) & (v > 0.4) & inside & ~light
    w = np.stack([_soft(grass, 3), _soft(dirt, 3), _soft(rock, 2), _soft(path, 1.2)], -1)
    return (np.clip(w, 0, 1) * 255).astype(np.uint8)


def preview(mat: np.ndarray) -> Image.Image:
    cols = np.array([[110, 150, 50], [120, 85, 50], [170, 165, 155], [235, 228, 205]], np.float32)
    w = mat.astype(np.float32) / 255.0
    base = np.full(mat.shape[:2] + (3,), 40.0)
    for i in range(4):
        base = base * (1 - w[..., i:i + 1]) + cols[i] * w[..., i:i + 1]
    return Image.fromarray(base.astype(np.uint8))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("codes", nargs="+")
    ap.add_argument("--preview", action="store_true")
    args = ap.parse_args()
    MATERIAL.mkdir(parents=True, exist_ok=True)
    for code in args.codes:
        img = Image.open(TILES / f"Tile{code}.png").convert("RGBA")
        mat = material_map(img, tile_masks(code, img)[1])
        Image.fromarray(mat, "RGBA").save(MATERIAL / f"{code}.png", optimize=True)
        print(f"{code}: anyagtérkép -> {MATERIAL / f'{code}.png'}")
        if args.preview:
            OUT.mkdir(parents=True, exist_ok=True)
            preview(mat).save(OUT / f"material_{code}.png")


if __name__ == "__main__":
    main()
