"""Map token art from the game assets (search / explore / person / threat tokens).

    python tools/find_token_art.py                    # lists the token textures
    python tools/find_token_art.py --export           # saves them to data/tokens/<name>.png (used by the map window)
    python tools/find_token_art.py --pattern "atlas"  # lists other textures / sprites by name
"""

import argparse
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from deps import ensure  # noqa: E402
ensure("UnityPy")
import UnityPy  # noqa: E402
from find_text_assets import candidates  # noqa: E402

TOKEN_RE = r"-Token$|^Fortified Token$|^Difficult Terrain Token$"
OUT = Path(__file__).resolve().parent.parent / "data" / "tokens"


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--pattern", default=TOKEN_RE)
    ap.add_argument("--export", action="store_true")
    args = ap.parse_args()
    pat = re.compile(args.pattern, re.I)
    if args.export:
        OUT.mkdir(parents=True, exist_ok=True)
    for path in candidates():
        try:
            env = UnityPy.load(str(path))
        except Exception:
            continue
        for obj in env.objects:
            if obj.type.name not in ("Texture2D", "Sprite"):
                continue
            try:
                name = obj.peek_name() or ""
            except Exception:
                continue
            if not pat.search(name):
                continue
            size = ""
            if obj.type.name == "Texture2D":
                try:
                    img = obj.read().image
                    size = f"{img.width}x{img.height}"
                    if args.export:
                        img.save(OUT / f"{re.sub(r'[^\w .-]+', '_', name)}.png")
                except Exception as e:
                    size = f"hiba: {e}"
            print(f"{path.name}\t{obj.type.name}\t{name}\t{size}")


if __name__ == "__main__":
    main()
