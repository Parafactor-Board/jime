"""A lapkép rávetett jelei: iránytű, lapkód-címke és játékikonok. A dombormű (height.py --relief) ezeket síkban hagyja.

Iránytű: a legvilágosabb, színtelen négyzet (minden lapon egy van). Lapkód és ikonok: normalizált
keresztkorreláció a REFS-ben megadott minta-kivágásokkal, több méretben. Minden helyben fut.

    python tools/tile_marks.py 403B 400A [--preview]       # téglalapok kiírása (+ ellenőrző kép)
    python tools/tile_marks.py --sheet 24                  # ellenőrző lap az első 24 lapképről
"""
from __future__ import annotations

import argparse
import sys
from functools import lru_cache
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parents[1]
TILES = ROOT / "data" / "tiles"
OUT = ROOT / "downloads" / "anim_test"

COMPASS_WIN = 90          # px, az iránytű belső világos négyzete
COMPASS_HALF = 64         # px, a síkban maradó négyzet fele
WORK = 2                  # a mintaillesztés felbontás-osztója
# név: (lapkód, x0, y0, x1, y1, küszöb, kihagyott belső rész a kivágáson belül vagy None)
# A lapkód-címke szövege lapról lapra más, ezért ott csak a keret számít.
REFS = {
    "ikon": ("403B", 588, 376, 622, 410, 0.7, None),
    "háromszög": ("104B", 291, 565, 312, 585, 0.65, None),   # fehér háromszögjel (barlang, belső tér)
}
ANGLES = {"ikon": (0,), "háromszög": tuple(range(0, 360, 15))}
WORKS = {"ikon": WORK, "háromszög": 1}                       # a kis jeleket teljes felbontásban keresi
BADGE_HALF = (58, 42)     # px, a síkban maradó téglalap fele (a címke el lehet forgatva)
BADGE_MIN = 0.03          # minden lapon pontosan egy címke van, ezért a legjobb találat számít
MIN_STD = 6.0             # ennél egyszínűbb ablakban nincs találat
SCALES = (0.85, 1.0, 1.15)
MARGIN = 6                # px ráhagyás a talált téglalapon


def _gray(img: Image.Image) -> np.ndarray:
    a = np.asarray(img.getchannel("A"), np.float32) / 255.0
    g = np.asarray(img.convert("L"), np.float32)
    mean = (g * a).sum() / max(a.sum(), 1)
    return g * a + mean * (1 - a)


def _load(code: str) -> Image.Image:
    return Image.open(TILES / f"Tile{code}.png").convert("RGBA")


@lru_cache(maxsize=None)
def _template(name: str, scale: float, angle: float = 0.0) -> tuple[np.ndarray, np.ndarray]:
    code, x0, y0, x1, y1, _, hole = REFS[name]
    img = _load(code).crop((x0, y0, x1, y1))
    mask = Image.new("L", img.size, 255)
    if hole:
        mask.paste(0, hole)
    work = WORKS[name]
    w, h = max(4, round(img.width * scale / work)), max(4, round(img.height * scale / work))
    gray = Image.fromarray(_gray(img)).resize((w, h), Image.LANCZOS)
    mask = mask.resize((w, h), Image.NEAREST)
    if angle:
        gray = gray.rotate(angle, Image.BICUBIC, expand=True)
        mask = mask.rotate(angle, Image.NEAREST, expand=True)
    return np.asarray(gray, np.float32), (np.asarray(mask) > 127).astype(np.float32)


def _corr(a: np.ndarray, b: np.ndarray, shape: tuple[int, int], out: tuple[int, int]) -> np.ndarray:
    c = np.fft.irfft2(np.fft.rfft2(a, shape) * np.conj(np.fft.rfft2(b, shape)), shape)
    return c[:out[0], :out[1]]


def ncc(image: np.ndarray, tmpl: np.ndarray, mask: np.ndarray) -> np.ndarray:
    """Maszkolt normalizált keresztkorreláció (FFT); az eredmény [i, j] a minta bal felső sarka.
    Az egyszínű ablakok (szórás < MIN_STD) -1-et kapnak."""
    th, tw = tmpl.shape
    n = mask.sum()
    t = (tmpl - (tmpl * mask).sum() / n) * mask
    tn = np.sqrt((t * t).sum())
    H, W = image.shape
    shape, out = (H + th, W + tw), (H - th + 1, W - tw + 1)
    num = _corr(image, t, shape, out)
    s1 = _corr(image, mask, shape, out)
    s2 = _corr(image * image, mask, shape, out)
    var = np.maximum(s2 - s1 * s1 / n, 0)
    score = num / np.maximum(np.sqrt(var) * tn, 1e-6)
    return np.where(var / n > MIN_STD ** 2, score, -1.0)


class _Prepared:
    """Ugyanarra a képre sok mintát illeszt: a kép (és négyzete) FFT-je csak egyszer készül."""
    PAD = 96

    def __init__(self, image: np.ndarray):
        self.H, self.W = image.shape
        self.shape = (self.H + self.PAD, self.W + self.PAD)
        self.f1 = np.fft.rfft2(image, self.shape)
        self.f2 = np.fft.rfft2(image * image, self.shape)

    def ncc(self, tmpl: np.ndarray, mask: np.ndarray) -> np.ndarray:
        th, tw = tmpl.shape
        n = mask.sum()
        t = (tmpl - (tmpl * mask).sum() / n) * mask
        tn = np.sqrt((t * t).sum())
        out = (self.H - th + 1, self.W - tw + 1)

        def corr(f, k):
            return np.fft.irfft2(f * np.conj(np.fft.rfft2(k, self.shape)), self.shape)[:out[0], :out[1]]

        num, s1, s2 = corr(self.f1, t), corr(self.f1, mask), corr(self.f2, mask)
        var = np.maximum(s2 - s1 * s1 / n, 0)
        score = num / np.maximum(np.sqrt(var) * tn, 1e-6)
        return np.where(var / n > MIN_STD ** 2, score, -1.0)


def compass(img: Image.Image) -> tuple[float, float]:
    """Az iránytű középpontja (px)."""
    mask = np.asarray(img.getchannel("A")) > 127
    f = np.asarray(img.convert("RGB"), np.float32) / 255
    score = f.mean(2) * (1 - 2 * (f.max(2) - f.min(2)))
    score[~mask] = -1
    w = COMPASS_WIN
    ii = np.pad(score, ((1, 0), (1, 0))).cumsum(0).cumsum(1)
    s = ii[w:, w:] - ii[:-w, w:] - ii[w:, :-w] + ii[:-w, :-w]
    y, x = np.unravel_index(np.argmax(s), s.shape)
    return x + w / 2, y + w / 2


def _disk(r0: float, r1: float) -> np.ndarray:
    r = int(np.ceil(r1))
    yy, xx = np.mgrid[-r:r + 1, -r:r + 1]
    d = np.hypot(xx, yy)
    k = ((d >= r0) & (d <= r1)).astype(np.float32)
    return k / k.sum()


def _conv_same(a: np.ndarray, k: np.ndarray) -> np.ndarray:
    kh, kw = k.shape
    shape = (a.shape[0] + kh, a.shape[1] + kw)
    c = np.fft.irfft2(np.fft.rfft2(a, shape) * np.fft.rfft2(k, shape), shape)
    return c[kh // 2:kh // 2 + a.shape[0], kw // 2:kw // 2 + a.shape[1]]


def _components(mask: np.ndarray) -> list[np.ndarray]:
    """4-szomszédos összefüggő részek -> az egyes részek (y, x) indextömbjei."""
    from collections import deque
    seen = np.zeros(mask.shape, bool)
    H, W = mask.shape
    out = []
    for y0, x0 in zip(*np.nonzero(mask)):
        if seen[y0, x0]:
            continue
        seen[y0, x0] = True
        q, pts = deque([(y0, x0)]), []
        while q:
            y, x = q.popleft()
            pts.append((y, x))
            for yy, xx in ((y + 1, x), (y - 1, x), (y, x + 1), (y, x - 1)):
                if 0 <= yy < H and 0 <= xx < W and mask[yy, xx] and not seen[yy, xx]:
                    seen[yy, xx] = True
                    q.append((yy, xx))
        out.append(np.array(pts))
    return out


def badge(img: Image.Image, exclude: tuple[int, int, int, int]) -> tuple[float, float, float]:
    """-> (x, y, pontszám) a lapkód-címke közepére.

    A címke belseje halvány és szinte színtelen, kb. 70 × 30 px-es kerekded folt, benne sötét felirattal
    (a zöld és az ezüst keretű változatban is). A sötét betűk kitöltése után a halvány foltok közül azt
    választja, amelyik méretben, tömörségben és a betűk arányában a legjobban illik."""
    small = img.resize((img.width // WORK, img.height // WORK), Image.BOX)
    a = np.asarray(small, np.float32)
    lum = a[..., :3].mean(2)
    sat = a[..., :3].max(2) - a[..., :3].min(2)
    # a lap bézs szegélye és a bézs sziklák kiesnek (ott a piros > zöld), a címke zöldes vagy szürke
    pale = (lum > 140) & (sat < 45) & (a[..., 1] >= a[..., 0] - 3) & (a[..., 3] > 200)
    # betűk kitöltése (zárás), majd erodálás: a vékony hidak a halvány környezet felé elszakadnak
    filled = np.asarray(Image.fromarray(pale.astype(np.uint8) * 255).filter(ImageFilter.MaxFilter(5))
                        .filter(ImageFilter.MinFilter(5)).filter(ImageFilter.MinFilter(5))) > 127
    x0, y0, x1, y1 = (v // WORK for v in exclude)
    filled[max(0, y0):y1, max(0, x0):x1] = False
    best = (0.0, 0.0, 0.0)
    for pts in _components(filled):
        n = len(pts)
        if not 60 <= n <= 700:           # 1/2 felbontáson, erodálva
            continue
        ys, xs = pts[:, 0], pts[:, 1]
        cy, cx = ys.mean(), xs.mean()
        cov = np.cov(np.stack([xs, ys]))
        ev = np.sort(np.linalg.eigvalsh(cov))[::-1]
        if ev[1] <= 0:
            continue
        aspect = float(np.sqrt(ev[0] / ev[1]))
        solidity = n / (np.pi * 2 * np.sqrt(ev[0]) * 2 * np.sqrt(ev[1]))   # kitöltött ellipszishez képest
        dark = float((lum[ys, xs] < 110).mean())                          # felirat a folt belsejében
        s = (np.exp(-((aspect - 2.0) / 0.8) ** 2) * np.clip(solidity, 0, 1)
             * np.exp(-((dark - 0.2) / 0.15) ** 2))
        if s > best[2]:
            best = (float(cx * WORK), float(cy * WORK), float(s))
    return best


TORCH_MIN = 0.15          # a világos, meleg fénypont erőssége a környezetéhez képest
TORCH_DARK = 72           # csak ennél sötétebb környezetben (belső tér, barlang); szabadtéren nincs fáklya


def torches(img: Image.Image) -> list[tuple[int, int, float]]:
    """-> [(x, y, erősség)]: kis, világos, meleg színű fénypontok sötét környezetben (fáklyák, mécsesek)."""
    a = np.asarray(img.convert("RGBA"), np.float32)
    r, g, b, al = a[..., 0], a[..., 1], a[..., 2], a[..., 3]
    inside = (al > 200).astype(np.float32)
    lum = (r + g + b) / 3
    warm = np.clip((lum - 140) / 80, 0, 1) * np.clip((r - b - 25) / 60, 0, 1) * (g > r * 0.6) * inside
    dog = _conv_same(warm, _disk(0, 4)) - _conv_same(warm, _disk(0, 26))
    env = _conv_same(lum * inside, _disk(0, 40)) / np.maximum(_conv_same(inside, _disk(0, 40)), 1e-3)
    return [(x, y, v) for x, y, v in _peaks(dog, TORCH_MIN, 20) if env[y, x] < TORCH_DARK]


def _peaks(score: np.ndarray, thr: float, radius: int) -> list[tuple[int, int, float]]:
    out = []
    s = score.copy()
    while True:
        i = int(np.argmax(s))
        y, x = divmod(i, s.shape[1])
        v = float(s[y, x])
        if v < thr:
            return out
        out.append((x, y, v))
        s[max(0, y - radius):y + radius + 1, max(0, x - radius):x + radius + 1] = -1


def find_marks(code: str) -> list[dict]:
    """-> [{"name", "rect": (x0, y0, x1, y1), "score"}] a lapkép pixeleiben."""
    img = _load(code)
    W, H = img.size
    marks = []
    cx, cy = compass(img)
    marks.append({"name": "iránytű", "score": 1.0,
                  "rect": (int(cx - COMPASS_HALF), int(cy - COMPASS_HALF), int(cx + COMPASS_HALF), int(cy + COMPASS_HALF))})
    bx, by, bs = badge(img, marks[0]["rect"])
    if bs >= BADGE_MIN:
        marks.append({"name": "lapkód", "score": round(bs, 3),
                      "rect": (int(bx - BADGE_HALF[0]), int(by - BADGE_HALF[1]),
                               int(bx + BADGE_HALF[0]), int(by + BADGE_HALF[1]))})
    for name, ref in REFS.items():
        thr, work = ref[5], WORKS[name]
        small = _gray(img.resize((W // work, H // work), Image.LANCZOS)) if work > 1 else _gray(img)
        inside = np.asarray(img.getchannel("A").resize((W // work, H // work)), np.float32) > 127
        prep = _Prepared(small)
        best: list[tuple[float, tuple[int, int, int, int]]] = []
        for scale in SCALES:
            for angle in ANGLES[name]:
                t, tmask = _template(name, scale, angle)
                th, tw = t.shape
                sc = prep.ncc(t, tmask)
                cen = inside[th // 2:th // 2 + sc.shape[0], tw // 2:tw // 2 + sc.shape[1]]
                sc = np.where(cen, sc, -1)
                for x, y, v in _peaks(sc, thr, max(th, tw)):
                    best.append((v, (x * work, y * work, (x + tw) * work, (y + th) * work)))
        best.sort(reverse=True)
        kept: list[tuple[float, tuple[int, int, int, int]]] = []
        for v, r in best:
            if all(_iou(r, k[1]) < 0.2 for k in kept) and all(_iou(r, m["rect"]) < 0.2 for m in marks):
                kept.append((v, r))
        for v, (x0, y0, x1, y1) in kept:
            marks.append({"name": name, "score": round(v, 3),
                          "rect": (x0 - MARGIN, y0 - MARGIN, x1 + MARGIN, y1 + MARGIN)})
    for m in marks:
        x0, y0, x1, y1 = m["rect"]
        m["rect"] = (max(0, x0), max(0, y0), min(W, x1), min(H, y1))
    return marks


def _iou(a, b) -> float:
    ix = max(0, min(a[2], b[2]) - max(a[0], b[0]))
    iy = max(0, min(a[3], b[3]) - max(a[1], b[1]))
    inter = ix * iy
    union = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / union if union else 0.0


def draw(code: str, marks: list[dict], size: int = 512) -> Image.Image:
    img = _load(code).convert("RGB")
    d = ImageDraw.Draw(img)
    for m in marks:
        d.rectangle(m["rect"], outline=(255, 0, 0), width=6)
        d.text((m["rect"][0], m["rect"][3] + 4), f"{m['name']} {m['score']}", fill=(255, 0, 0), font_size=30)
    d.text((10, 10), code, fill=(255, 255, 255), font_size=48)
    return img.resize((size, size), Image.LANCZOS)


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("codes", nargs="*")
    ap.add_argument("--preview", action="store_true")
    ap.add_argument("--sheet", type=int, default=0, help="ellenőrző lap az első N lapképről")
    ap.add_argument("--start", type=int, default=0)
    args = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    if args.sheet:
        codes = sorted(p.stem[4:] for p in TILES.glob("Tile*.png"))[args.start:args.start + args.sheet]
        cols = 6
        sheet = Image.new("RGB", (cols * 340, (len(codes) + cols - 1) // cols * 340), (40, 40, 40))
        for i, code in enumerate(codes):
            marks = find_marks(code)
            print(code, [(m["name"], m["score"]) for m in marks])
            sheet.paste(draw(code, marks, 340), (i % cols * 340, i // cols * 340))
        dest = OUT / f"marks_sheet_{args.start}.png"
        sheet.save(dest)
        print(f"ellenőrző lap: {dest}")
        return
    for code in args.codes:
        marks = find_marks(code)
        print(code, " ".join(f"--flat {','.join(map(str, m['rect']))}" for m in marks),
              [(m["name"], m["score"]) for m in marks])
        if args.preview:
            dest = OUT / f"marks_{code}.png"
            draw(code, marks).save(dest)
            print(f"  ellenőrző kép: {dest}")


if __name__ == "__main__":
    main()
