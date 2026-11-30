"""Magasságtérkép becslése a lapkaképekből (Depth Anything V2 Small, ONNX).

    python tools/height.py 400A [--size 518] [--preview]
    python tools/height.py 400A --relief [--flat X0,Y0,X1,Y1] [--reuse] [--no-auto-flat] [--preview]

Kimenet: data/tiles/height_auto/<kód>.png (szürke: világos = magas, sötét = mély).
--relief: a lapot átfedő kivágásokban elemzi, kivonja a nagy léptékű lejtést (a modell a lapot ferdén
fényképezett kártyának látja), a talajt 128-ra teszi: data/tiles/relief/<kód>.png. Ezt a 3D nézet a
tile.json "height_map": "tiles/relief/<kód>.png" kulcsával használja. Minden helyben fut.
Az iránytű, a lapkód-címke és a felismert ikonok (tools/tile_marks.py) maguktól síkban maradnak; a --flat
téglalapok ezekhez adódnak hozzá (pl. ha a címkét nem találja). A sötét lapokon a fáklyák fénye lobog (B csatorna).
A jime3d/tiles/<kód>/tile.json kézi javításai: "flat_px" (síkban marad), "still_px" (nem ring, nem lobog),
"torches": false (nincs automatikus fáklya), és a data/tiles/sway/<kód>.png kézi lombjelölés
(tools/sway_from_marks.py), "torch_px": [[x, y], ...] (kézzel megadott fáklyák);
a téglalapok [[x0, y0, x1, y1], ...], minden lapkép-pixelben.
A --preview a downloads/anim_test/height_<kód>.png ellenőrző képet is elkészíti
(eredeti | magasság | domborzati árnyékolás).
"""
from __future__ import annotations

import argparse
from functools import lru_cache
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter

ROOT = Path(__file__).resolve().parents[1]
TILES = ROOT / "data" / "tiles"
AUTO = TILES / "height_auto"
RELIEF = TILES / "relief"
MODEL = ROOT / "data" / "models" / "depth_anything_v2_small.onnx"
MEAN = np.array([0.485, 0.456, 0.406], np.float32)
STD = np.array([0.229, 0.224, 0.225], np.float32)


@lru_cache(maxsize=1)
def _session():
    import onnxruntime as ort
    return ort.InferenceSession(str(MODEL), providers=["CPUExecutionProvider"])


def estimate(img: Image.Image, size: int = 518) -> np.ndarray:
    """0..1 magasság a lapka méretében; a lapkán kívül a lapka mediánja."""
    size = size // 14 * 14
    alpha = np.asarray(img.getchannel("A"), np.float32) / 255.0
    flat = Image.new("RGB", img.size, (110, 100, 70))
    flat.paste(img.convert("RGB"), mask=img.getchannel("A"))
    x = np.asarray(flat.resize((size, size), Image.BICUBIC), np.float32) / 255.0
    x = ((x - MEAN) / STD).transpose(2, 0, 1)[None]
    depth = _session().run(None, {"pixel_values": x})[0][0]
    h = np.asarray(Image.fromarray(depth.astype(np.float32)).resize(img.size, Image.BICUBIC))
    inside = alpha > 0.5
    lo, hi = np.percentile(h[inside], [2, 98])
    h = np.clip((h - lo) / max(hi - lo, 1e-6), 0, 1)
    h[~inside] = np.median(h[inside])
    return h


def _infer(rgb: Image.Image, size: int) -> np.ndarray:
    x = np.asarray(rgb.resize((size, size), Image.BICUBIC), np.float32) / 255.0
    x = ((x - MEAN) / STD).transpose(2, 0, 1)[None]
    depth = _session().run(None, {"pixel_values": x})[0][0]
    return np.asarray(Image.fromarray(depth.astype(np.float32)).resize(rgb.size, Image.BICUBIC))


def fill_outside(img: Image.Image) -> Image.Image:
    """A lapon kívüli részt a lap elmosott színeivel tölti ki, hogy a modell ne lásson „kártyaszélt”."""
    a = np.asarray(img.getchannel("A"), np.float32) / 255.0
    rgb = np.asarray(img.convert("RGB"), np.float32)
    out = rgb.copy()
    known = a > 0.5
    for radius in (6, 20, 60, 160):
        pre = Image.fromarray((rgb * known[..., None]).astype(np.uint8)).filter(ImageFilter.GaussianBlur(radius))
        cov = Image.fromarray((known * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(radius))
        c = np.asarray(cov, np.float32)[..., None] / 255.0
        fill = np.asarray(pre, np.float32) / np.maximum(c, 1e-3)
        ok = (c[..., 0] > 0.02) & ~known
        out[ok] = np.clip(fill[ok], 0, 255)
        rgb, known = out.copy(), known | ok
    return Image.fromarray(out.astype(np.uint8))


def masked_lowpass(h: np.ndarray, inside: np.ndarray, sigma: float, scale: int = 4) -> np.ndarray:
    """Elmosás csak a lapon belüli értékekből (kisebb felbontáson számolva)."""
    size = (h.shape[1] // scale, h.shape[0] // scale)
    m = inside.astype(np.float32)
    num = np.asarray(Image.fromarray((h * m).astype(np.float32)).resize(size, Image.BOX))
    den = np.asarray(Image.fromarray(m).resize(size, Image.BOX))
    num, den = blur(num, sigma / scale), blur(den, sigma / scale)
    low = num / np.maximum(den, 1e-4)
    return np.asarray(Image.fromarray(low.astype(np.float32)).resize((h.shape[1], h.shape[0]), Image.BICUBIC))


def estimate_merged(img: Image.Image, crop: int = 384, stride: int = 192, size: int = 518) -> np.ndarray:
    """Részletes mélység: átfedő kivágásokon futtatva, mindegyiket az egész képes becsléshez igazítva
    (skála + eltolás), majd ablakozva összemosva. Nagyobb érték = közelebb = magasabb."""
    inside = np.asarray(img.getchannel("A")) > 127
    rgb = fill_outside(img)
    glob = _infer(rgb, size)
    w, h = img.size
    acc = np.zeros((h, w), np.float64)
    wsum = np.zeros((h, w), np.float64)
    win1 = np.hanning(crop + 2)[1:-1]
    win = np.outer(win1, win1) + 1e-3
    xs = sorted(set(list(range(0, w - crop, stride)) + [w - crop]))
    ys = sorted(set(list(range(0, h - crop, stride)) + [h - crop]))
    for y in ys:
        for x in xs:
            m = inside[y:y + crop, x:x + crop]
            if m.mean() < 0.08:
                continue
            d = _infer(rgb.crop((x, y, x + crop, y + crop)), size)
            g = glob[y:y + crop, x:x + crop]
            a_mat = np.stack([d[m], np.ones(int(m.sum()))], 1)
            (a, b), *_ = np.linalg.lstsq(a_mat, g[m], rcond=None)
            if a <= 0:
                a = g[m].std() / max(d[m].std(), 1e-6)
                b = g[m].mean() - a * d[m].mean()
            acc[y:y + crop, x:x + crop] += win * (a * d + b)
            wsum[y:y + crop, x:x + crop] += win
    return np.where(wsum > 0, acc / np.maximum(wsum, 1e-9), glob).astype(np.float32)


def estimate_relief(img: Image.Image, trend: float = 110, ground: int = 41, crop: int = 384,
                    stride: int = 192, merged: np.ndarray | None = None) -> np.ndarray:
    """Dombormű a lapképből, 0..1 (0.5 = sík talaj, e fölött kiemelkedés).

    A modell a lapot ferdén fényképezett kártyának látja, ezért a nagy léptékű lejtést (trend px szórású
    elmosás) kivonjuk; a talajszintet a környezet alsó szintje adja (ground px ablakú minimum, elmosva),
    így a talaj 0 körül marad, a fák, sziklák és falak kiemelkednek."""
    inside = np.asarray(img.getchannel("A")) > 127
    if merged is None:
        merged = estimate_merged(img, crop, stride)
    rel = merged - masked_lowpass(merged, inside, trend)
    rel[~inside] = 0.0
    if ground > 0:
        half = Image.fromarray(rel).resize((rel.shape[1] // 2, rel.shape[0] // 2), Image.BILINEAR)
        base = half.filter(ImageFilter.MinFilter(ground // 2 * 2 + 1))
        base = np.asarray(base.resize((rel.shape[1], rel.shape[0]), Image.BICUBIC))
        base = masked_lowpass(base, inside, ground * 0.5, 2)
        rel = rel - 0.7 * base
    hi = np.percentile(rel[inside], 99.5)
    rel = np.clip(rel / max(hi, 1e-6), -1.0, 1.0)
    rel[~inside] = 0.0
    return 0.5 + 0.5 * rel


def blur(a: np.ndarray, sigma: float) -> np.ndarray:
    r = int(sigma * 3)
    k = np.exp(-0.5 * (np.arange(-r, r + 1) / sigma) ** 2)
    k /= k.sum()
    a = np.pad(a, r, mode="edge")
    a = np.apply_along_axis(np.convolve, 0, a, k, mode="valid")
    return np.apply_along_axis(np.convolve, 1, a, k, mode="valid")


def hillshade(h: np.ndarray, azimuth: float = 315, altitude: float = 45, z: float = 60) -> np.ndarray:
    gy, gx = np.gradient(h * z)
    az, alt = np.radians(azimuth), np.radians(altitude)
    lx, ly, lz = np.cos(alt) * np.sin(az), -np.cos(alt) * np.cos(az), np.sin(alt)
    n = np.sqrt(gx * gx + gy * gy + 1)
    shade = (-gx * lx - gy * ly + lz) / n
    return np.clip(shade / lz, 0, 2)


def save_relief(code: str, crop: int = 176, stride: int = 88, flat: list[tuple[int, int, int, int]] | None = None,
                reuse: bool = False, still: list[tuple[int, int, int, int]] | None = None,
                torch_points: list[tuple[int, int, float]] | None = None) -> Path:
    """data/tiles/relief/<kód>.png: R = magasság (128 = sík talaj, e fölött kiemelkedés), G = ringó lomb,
    B = fáklyafény (jime3d tile.json "height_map"). A still téglalapokban semmi nem ring.

    Lesimítja az ösvényeket és mezőhatárokat (anyagtérkép A csatornája), a vizet (maszk R) és a megadott
    téglalapokat (pl. iránytű). A nyers mélység a <kód>_depth.npy fájlban marad (reuse: újraszámolás nélkül)."""
    img = Image.open(TILES / f"Tile{code}.png").convert("RGBA")
    RELIEF.mkdir(parents=True, exist_ok=True)
    cache = RELIEF / f"{code}_depth.npy"
    if reuse and cache.is_file():
        merged = np.load(cache)
    else:
        merged = estimate_merged(img, crop, stride)
        np.save(cache, merged)
    rel = estimate_relief(img, trend=60, ground=41, merged=merged) - 0.5
    keep = np.ones(rel.shape, np.float32)
    material = TILES / "material" / f"{code}.png"
    if material.is_file():
        path = np.asarray(Image.open(material).convert("RGBA").getchannel("A"), np.float32) / 255.0
        keep *= 1.0 - np.clip(path * 1.5, 0, 1)
    for name in ("masks", "masks_auto"):
        mask = TILES / name / f"{code}.png"
        if mask.is_file():
            water = np.asarray(Image.open(mask).convert("RGB").getchannel("R"), np.float32) / 255.0
            keep *= 1.0 - np.clip(water * 1.5, 0, 1)
            break
    for x0, y0, x1, y1 in flat or []:
        keep[y0:y1, x0:x1] = 0.0
    keep = blur(keep, 4.0)
    rel = np.sign(rel) * (np.abs(rel) * 2.0) ** 0.65 / 2.0   # a gyengébben felismert fák is kiemelkedjenek
    rel = np.clip(blur(rel * keep, 1.5), -0.5, 0.5)
    # G csatorna: a szélben ringó lomb (kiemelkedő ÉS lombszínű, nem ösvény, nem szikla).
    leaf = np.zeros(rel.shape, np.float32)
    for name in ("masks", "masks_auto"):
        mask = TILES / name / f"{code}.png"
        if mask.is_file():
            leaf = np.maximum(leaf, np.asarray(Image.open(mask).convert("RGB").getchannel("G"), np.float32) / 255.0)
    if material.is_file():
        rock = np.asarray(Image.open(material).convert("RGBA").getchannel("B"), np.float32) / 255.0
        leaf *= 1.0 - np.clip(rock * 2.0, 0, 1)
    sway = np.clip(leaf * 1.5, 0, 1) * np.clip(rel / 0.06, 0, 1) * keep
    # nyitás: az apró, elszórt foltok (épületek, szikla szélei) kiesnek, csak az összefüggő lombok ringanak
    core = Image.fromarray((sway > 0.3).astype(np.uint8) * 255).filter(ImageFilter.MinFilter(9)) \
        .filter(ImageFilter.MaxFilter(13))
    sway *= np.asarray(core, np.float32) / 255.0
    marked = TILES / "sway" / f"{code}.png"           # kézzel jelölt lombok (tools/sway_from_marks.py)
    if marked.is_file():
        sway = np.maximum(sway, np.asarray(Image.open(marked).convert("L"), np.float32) / 255.0)
    for x0, y0, x1, y1 in still or []:
        sway[y0:y1, x0:x1] = 0.0
    sway = blur(sway, 3.0)
    glow = np.zeros(rel.shape, np.float32)
    if torch_points:
        yy, xx = np.mgrid[0:rel.shape[0], 0:rel.shape[1]]
        for x, y, v in torch_points:
            glow = np.maximum(glow, np.exp(-((xx - x) ** 2 + (yy - y) ** 2) / (2 * 16.0 ** 2)))
        for x0, y0, x1, y1 in still or []:
            glow[y0:y1, x0:x1] = 0.0
    out = RELIEF / f"{code}.png"
    rgb = np.stack([np.round((rel + 0.5) * 255), np.round(np.clip(sway, 0, 1) * 255),
                    np.round(np.clip(glow, 0, 1) * 255)], -1)
    Image.fromarray(rgb.astype(np.uint8), "RGB").save(out)
    return out


def save_auto(code: str, size: int = 518) -> Path:
    img = Image.open(TILES / f"Tile{code}.png").convert("RGBA")
    h = estimate(img, size)
    AUTO.mkdir(parents=True, exist_ok=True)
    out = AUTO / f"{code}.png"
    Image.fromarray((h * 255).astype(np.uint8)).save(out)
    return out


def preview(code: str, h: np.ndarray, dest: Path) -> None:
    img = Image.open(TILES / f"Tile{code}.png").convert("RGBA")
    rgb = np.asarray(img.convert("RGB"), np.float32)
    soft = blur(h, 3)
    shaded = np.clip(rgb * (0.35 + 0.65 * hillshade(soft))[..., None], 0, 255).astype(np.uint8)
    panels = [img.convert("RGB"), Image.fromarray((h * 255).astype(np.uint8)).convert("RGB"),
              Image.fromarray(shaded)]
    sheet = Image.new("RGB", (img.width * 3, img.height))
    for i, p in enumerate(panels):
        sheet.paste(p, (i * img.width, 0))
    sheet.resize((sheet.width // 2, sheet.height // 2), Image.LANCZOS).save(dest)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("codes", nargs="+")
    ap.add_argument("--size", type=int, default=518)
    ap.add_argument("--preview", action="store_true")
    ap.add_argument("--relief", action="store_true", help="részletes dombormű -> data/tiles/relief/<kód>.png")
    ap.add_argument("--flat", action="append", default=[], metavar="X0,Y0,X1,Y1",
                    help="--relief: lesimítandó téglalap a lapkép pixeleiben (pl. iránytű)")
    ap.add_argument("--reuse", action="store_true", help="--relief: a korábban kiszámolt mélység újrahasználata")
    ap.add_argument("--no-auto-flat", action="store_true",
                    help="--relief: az iránytű, a lapkód és az ikonok automatikus felismerése nélkül (csak --flat)")
    args = ap.parse_args()
    for code in args.codes:
        if args.relief:
            import json
            from tile_marks import find_marks, torches, _load
            manifest = ROOT / "jime3d" / "tiles" / code / "tile.json"
            opts = json.loads(manifest.read_text(encoding="utf-8")) if manifest.is_file() else {}
            flat = [tuple(int(v) for v in f.split(",")) for f in args.flat]
            flat += [tuple(int(v) for v in r) for r in opts.get("flat_px", [])]
            still = [tuple(int(v) for v in r) for r in opts.get("still_px", [])]
            if not args.no_auto_flat:
                for m in find_marks(code):
                    flat.append(m["rect"])
                    print(f"  sík: {m['name']} {','.join(map(str, m['rect']))}")
            points = torches(_load(code)) if opts.get("torches", True) else []
            points += [(int(p[0]), int(p[1]), 1.0) for p in opts.get("torch_px", [])]
            if points:
                print(f"  fáklya: {len(points)} db")
            out = save_relief(code, flat=flat, reuse=args.reuse, still=still, torch_points=points)
            print(f"{code}: {out}")
            if args.preview:
                h = np.asarray(Image.open(out).getchannel("R"), np.float32) / 255.0
                dest = ROOT / "downloads" / "anim_test" / f"relief_{code}.png"
                preview(code, h, dest)
                print(f"  ellenőrző kép: {dest}")
            continue
        out = save_auto(code, args.size)
        print(f"{code}: {out}")
        if args.preview:
            h = np.asarray(Image.open(out), np.float32) / 255.0
            dest = ROOT / "downloads" / "anim_test" / f"height_{code}_{args.size}.png"
            preview(code, h, dest)
            print(f"  ellenőrző kép: {dest}")


if __name__ == "__main__":
    main()
