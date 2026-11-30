"""Draws the Útitárs icon (data/icon.ico): a golden ring on a dark green tile, in the style of the launcher's icon
(core/indito/make_icon.py). Used by the Útitárs window, the map window and their taskbar button.

    python tools/make_icon.py
"""

from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

OUT = Path(__file__).resolve().parent.parent / "data" / "icon.ico"
SIZE = 512
GREEN_LIGHT = (46, 92, 62)
GREEN = (18, 40, 28)
GOLD = (236, 190, 82)
GOLD_DARK = (168, 116, 34)
SIZES = [(16, 16), (20, 20), (24, 24), (32, 32), (40, 40), (48, 48), (64, 64), (128, 128), (256, 256)]


def draw():
    img = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    for y in range(SIZE):   # vertical gradient, light at the top
        t = y / SIZE
        d.line([(0, y), (SIZE, y)], fill=tuple(round(a + (b - a) * t) for a, b in zip(GREEN_LIGHT, GREEN)) + (255,))
    mask = Image.new("L", (SIZE, SIZE), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, SIZE - 1, SIZE - 1], radius=SIZE // 5, fill=255)
    img.putalpha(mask)

    glow = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    ImageDraw.Draw(glow).ellipse([SIZE * 0.14, SIZE * 0.20, SIZE * 0.86, SIZE * 0.80], outline=GOLD + (150,),
                                 width=int(SIZE * 0.16))
    img.alpha_composite(glow.filter(ImageFilter.GaussianBlur(SIZE * 0.04)))
    d = ImageDraw.Draw(img)
    box = [SIZE * 0.17, SIZE * 0.23, SIZE * 0.83, SIZE * 0.77]   # the ring, seen slightly from above
    d.ellipse(box, outline=GOLD_DARK + (255,), width=int(SIZE * 0.13))
    inner = [box[0] + SIZE * 0.015, box[1] + SIZE * 0.01, box[2] - SIZE * 0.015, box[3] - SIZE * 0.025]
    d.ellipse(inner, outline=GOLD + (255,), width=int(SIZE * 0.085))
    return img


def main():
    OUT.parent.mkdir(parents=True, exist_ok=True)
    draw().save(OUT, sizes=SIZES)
    draw().save(OUT.with_suffix(".png"))
    print(OUT)


if __name__ == "__main__":
    main()
