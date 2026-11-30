"""Looks for map tile art in the game assets: textures / sprites / meshes / prefabs named like tile codes (100A, 308B).

    python tools/find_tile_art.py            # lists what exists
    python tools/find_tile_art.py --export   # saves the textures to data/tiles/<name>.png (used by the map window)
"""

import argparse
import collections
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from deps import ensure  # noqa: E402
ensure("UnityPy")
import UnityPy  # noqa: E402
from find_text_assets import candidates  # noqa: E402

TILE_RE = re.compile(r"(?<!\d)(\d{3})[_ ]?([AB])(?![a-z])", re.I)
OUT = Path(__file__).resolve().parent.parent / "data" / "tiles"


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--export", action="store_true")
    args = ap.parse_args()
    if args.export:
        OUT.mkdir(parents=True, exist_ok=True)
    found = collections.defaultdict(list)
    for path in candidates():
        try:
            env = UnityPy.load(str(path))
        except Exception:
            continue
        for obj in env.objects:
            if obj.type.name not in ("Texture2D", "Sprite", "Mesh", "GameObject"):
                continue
            try:
                name = obj.peek_name() or ""
            except Exception:
                try:
                    name = obj.read().m_Name
                except Exception:
                    continue
            if not TILE_RE.search(name):
                continue
            found[obj.type.name].append((path.name, name))
            if args.export and obj.type.name == "Texture2D":
                try:
                    obj.read().image.save(OUT / f"{name}.png")
                except Exception as e:
                    print(f"export hiba {name}: {e}")
    for kind, items in found.items():
        print(f"== {kind}: {len(items)}")
        for src, name in items[:25]:
            print(f"   {src}  {name}")


if __name__ == "__main__":
    main()
