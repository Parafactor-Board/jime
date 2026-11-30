"""Searches the game's Unity assets for TextAssets / MonoBehaviours containing a needle and dumps them.

    python tools/find_text_assets.py Dugan [--dump downloads/texts]
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from deps import ensure  # noqa: E402
ensure("UnityPy")
import UnityPy  # noqa: E402
from game_path import game_data  # noqa: E402


def candidates():
    GAME_DATA = game_data()
    for p in sorted(GAME_DATA.iterdir()):
        if p.is_file() and (p.suffix == ".assets" or p.name.startswith("level") and "." not in p.name):
            yield p
    yield from sorted((GAME_DATA / "StreamingAssets" / "bundles").glob("*"))


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("needle")
    ap.add_argument("--dump")
    args = ap.parse_args()
    needle = args.needle.encode("utf-8")
    out = Path(args.dump) if args.dump else None
    if out:
        out.mkdir(parents=True, exist_ok=True)

    for path in candidates():
        try:
            env = UnityPy.load(str(path))
        except Exception as e:
            print(f"skip {path.name}: {e}")
            continue
        for obj in env.objects:
            if obj.type.name not in ("TextAsset", "MonoBehaviour"):
                continue
            try:
                raw = obj.get_raw_data()
            except Exception:
                continue
            if needle not in raw:
                continue
            name = ""
            try:
                data = obj.read()
                name = getattr(data, "m_Name", "") or ""
            except Exception:
                data = None
            print(f"{path.name}  {obj.type.name}  path_id={obj.path_id}  name={name!r}  {len(raw)} bytes")
            if out:
                (out / f"{path.name}_{obj.path_id}_{name or 'noname'}.bin").write_bytes(raw)


if __name__ == "__main__":
    main()
