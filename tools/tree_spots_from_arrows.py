"""Egyedi fák helye a lapképen kézi, számozott piros nyilakból (képernyőkép) -> tile.json "tree_spots_px".

    python tools/tree_spots_from_arrows.py 400A nyilak.png [--write] [--preview]

A számozott jelvényeket (piros korong fehér gyűrűvel) a fehér képpontok csoportjai adják; a piros nyíltestet a
geodetikusan legközelebbi jelvényhez rendeli, a nyíl hegye a jelvénytől legtávolabbi piros képpont. A
képernyőképet a lapkép befoglaló téglalapjára illeszti (tree_areas_from_marks.register). Kimenet: a hegyek a
lapkép pixeleiben, a jelvények sorrendjében (balról jobbra, fentről le). --write: jime3d/tiles/<kód>/tile.json
"tree_spots_px" kulcsa; --preview: downloads/anim_test/tree_spots_<kód>.png.
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import deque
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

sys.path.insert(0, str(Path(__file__).parent))
from tree_areas_from_marks import PREVIEW, ROOT, TILES, bbox, components, red_mask  # noqa: E402


def register_excluding(shot: np.ndarray, mark: np.ndarray, tile_alpha: np.ndarray, top: float, bottom: float):
    bg = np.median(shot[int(shot.shape[0] * 0.5):, :8, :].reshape(-1, 3), axis=0)
    content = (np.abs(shot.astype(int) - bg).sum(2) > 40) & ~mark
    content[: int(shot.shape[0] * top)] = False
    content[int(shot.shape[0] * bottom):] = False
    sx0, sy0, sx1, sy1 = bbox(content)
    tx0, ty0, tx1, ty1 = bbox(tile_alpha > 128)
    s = ((sx1 - sx0) / (tx1 - tx0) + (sy1 - sy0) / (ty1 - ty0)) / 2
    return s, sx0 - tx0 * s, sy0 - ty0 * s


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("code")
    ap.add_argument("marked")
    ap.add_argument("--top", type=float, default=0.07, help="ennyi (arány) fent nem tartozik a képhez (eszköztár)")
    ap.add_argument("--bottom", type=float, default=0.93)
    ap.add_argument("--drop", action="append", default=[], metavar="X,Y",
                    help="hibás hegy elvetése (képernyőkép-pixel, 15 px sugárban)")
    ap.add_argument("--add", action="append", default=[], metavar="X,Y", help="kézi hegy (képernyőkép-pixel)")
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--preview", action="store_true")
    args = ap.parse_args()

    tile = Image.open(TILES / f"Tile{args.code}.png").convert("RGBA")
    shot = np.asarray(Image.open(args.marked).convert("RGB"))
    h, w = shot.shape[:2]
    red = red_mask(shot)
    near_red = np.asarray(Image.fromarray(red.astype(np.uint8) * 255).filter(ImageFilter.MaxFilter(7))) > 127
    white = (shot.min(2) > 200) & near_red
    badge_area = np.asarray(Image.fromarray(white.astype(np.uint8) * 255).filter(ImageFilter.MaxFilter(9))) > 127
    badges = []
    yy, xx = np.mgrid[-11:12, -11:12]
    disk = (xx ** 2 + yy ** 2) <= 121
    # A jelvény fehér számjegye: kb. 14×18 képpontos fehér folt, körülötte szinte csupa piros
    # (a fehér gyűrű darabjai körül csak ~35%). Az összeérő jelvények egy foltot adnak: méret szerint bontjuk.
    for pts in components(badge_area):
        ext = pts.max(0) - pts.min(0)
        if len(pts) < 150 or ext.min() < 10:
            continue
        n = max(1, round(len(pts) / 260)) if ext.max() > 30 else 1
        axis = 0 if ext[0] >= ext[1] else 1
        order_ = np.argsort(pts[:, axis])
        for part in np.array_split(pts[order_], n):
            cy, cx = part.mean(0)
            y, x = int(round(cy)), int(round(cx))
            if y < 11 or x < 11 or y + 12 > h or x + 12 > w:
                continue
            if red[y - 11:y + 12, x - 11:x + 12][disk].mean() < 0.75:
                continue
            badges.append((cx, cy))
    print(f"{len(badges)} jelvény")

    # A nyíltestek: a piros a jelvénykorongok nélkül. Egy nyíl a tövénél (a korong szélén) kapcsolódik a
    # jelvényéhez; a tövektől induló geodetikus távolság legnagyobb pontja a hegy.
    gy, gx = np.mgrid[0:h, 0:w]
    near_badge = np.zeros((h, w), bool)
    for cx, cy in badges:
        near_badge |= (gx - cx) ** 2 + (gy - cy) ** 2 <= 17 ** 2
    body = red & ~near_badge
    body[: int(h * args.top)] = False
    owner = np.full((h, w), -1, int)
    dist = np.full((h, w), -1, int)
    q = deque()
    for i, (cx, cy) in enumerate(badges):
        base = body & ((gx - cx) ** 2 + (gy - cy) ** 2 <= 26 ** 2)
        for y, x in zip(*np.nonzero(base)):
            if owner[y, x] < 0:
                owner[y, x] = i
                dist[y, x] = 0
                q.append((y, x))
    while q:
        y, x = q.popleft()
        for dy, dx in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            ny, nx = y + dy, x + dx
            if 0 <= ny < h and 0 <= nx < w and body[ny, nx] and owner[ny, nx] < 0:
                owner[ny, nx] = owner[y, x]
                dist[ny, nx] = dist[y, x] + 1
                q.append((ny, nx))
    tips = []
    for i in range(len(badges)):
        ys, xs = np.nonzero(owner == i)
        if len(ys) == 0:
            tips.append((badges[i][0], badges[i][1], 0))
            continue
        k = int(np.argmax(dist[ys, xs]))
        tips.append((float(xs[k]), float(ys[k]), int(dist[ys[k], xs[k]])))

    s, ox, oy = register_excluding(shot, near_red | badge_area, np.asarray(tile)[..., 3], args.top, args.bottom)
    print(f"illesztés: méretarány {s:.4f}, eltolás ({ox:.1f}, {oy:.1f})")
    order = sorted(range(len(badges)), key=lambda i: (round(badges[i][1] / 40), badges[i][0]))
    drops = [tuple(map(float, v.split(","))) for v in args.drop]
    spots = []
    for i in order:
        tx, ty, d = tips[i]
        if d < 15:
            print(f"  figyelem: a(z) {i}. jelvénynek nincs nyila")
            continue
        if any((tx - x) ** 2 + (ty - y) ** 2 <= 15 ** 2 for x, y in drops):
            continue
        spots.append([round((tx - ox) / s), round((ty - oy) / s)])
    for v in args.add:
        x, y = map(float, v.split(","))
        tips.append((x, y, 99))
        badges.append((x, y))
        spots.append([round((x - ox) / s), round((y - oy) / s)])
    print(f"{len(spots)} fa: {spots}")

    if args.write:
        path = ROOT / "jime3d" / "tiles" / args.code / "tile.json"
        data = json.loads(path.read_text(encoding="utf-8-sig"))
        data["tree_spots_px"] = spots
        path.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        print(f"-> {path.relative_to(ROOT)}")
    if args.preview:
        prev = tile.convert("RGB")
        d = ImageDraw.Draw(prev)
        for x, y in spots:
            d.ellipse((x - 6, y - 6, x + 6, y + 6), outline=(255, 0, 0), width=3)
        PREVIEW.mkdir(parents=True, exist_ok=True)
        prev.save(PREVIEW / f"tree_spots_{args.code}.png")
        dbg = Image.fromarray(shot.copy())
        d = ImageDraw.Draw(dbg)
        for i, (bx, by) in enumerate(badges):
            tx, ty, dd = tips[i]
            d.line((bx, by, tx, ty), fill=(0, 255, 0) if dd >= 15 else (0, 128, 255), width=2)
            d.ellipse((tx - 4, ty - 4, tx + 4, ty + 4), fill=(0, 255, 0) if dd >= 15 else (0, 128, 255))
        dbg.save(PREVIEW / f"tree_arrows_{args.code}.png")
    return 0


if __name__ == "__main__":
    sys.exit(main())
