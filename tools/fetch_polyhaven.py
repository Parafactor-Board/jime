"""CC0 assetek letöltése a Poly Havenről (https://polyhaven.com, api.polyhaven.com) a 3D nézethez.

    python tools/fetch_polyhaven.py                 # az alapkészlet (ASSETS)
    python tools/fetch_polyhaven.py rock_07 --res 2k

Modell: glTF (+ bin és textúrák) -> jime3d/thirdparty/polyhaven/<id>/; HDRI: .hdr -> jime3d/thirdparty/polyhaven/hdri/.
A fák csak a tools/bake_impostors.gd sütéséhez kellenek, futás közben az impostor-képek töltődnek be.
Csak letölt, semmit nem küld fel. A meglévő fájlokat nem tölti le újra.
"""
from __future__ import annotations

import argparse
import json
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEST = ROOT / "jime3d" / "thirdparty" / "polyhaven"
API = "https://api.polyhaven.com"
ASSETS = ["fir_sapling_medium", "island_tree_02", "tree_small_02",
          "rock_moss_set_01", "rock_moss_set_02", "rock_07", "rock_09"]
HDRIS = ["kloofendal_48d_partly_cloudy_puresky"]
UA = {"User-Agent": "jime3d-asset-fetch/1.0"}


def _get_json(url: str) -> dict:
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=60) as r:
        return json.load(r)


def _download(url: str, path: Path, size: int | None) -> None:
    if path.exists() and (size is None or path.stat().st_size == size):
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".part")
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=300) as r, open(tmp, "wb") as f:
        while chunk := r.read(1 << 20):
            f.write(chunk)
    tmp.replace(path)
    print(f"  {path.relative_to(ROOT)}")


def fetch_model(asset: str, res: str) -> None:
    files = _get_json(f"{API}/files/{asset}")
    entry = files["gltf"][res]["gltf"]
    out = DEST / asset
    _download(entry["url"], out / Path(entry["url"]).name, entry.get("size"))
    for rel, inc in (entry.get("include") or {}).items():
        _download(inc["url"], out / rel, inc.get("size"))
    # A glTF levéltextúrái JPG-k, az átlátszóság külön térkép (pl. leaves_alpha).
    for key, maps in files.items():
        if key.lower().endswith("alpha") and isinstance(maps, dict) and res in maps:
            png = maps[res].get("png") or next(iter(maps[res].values()))
            _download(png["url"], out / "textures" / Path(png["url"]).name, png.get("size"))


def fetch_hdri(asset: str, res: str) -> None:
    entry = _get_json(f"{API}/files/{asset}")["hdri"][res]["hdr"]
    _download(entry["url"], DEST / "hdri" / Path(entry["url"]).name, entry.get("size"))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("assets", nargs="*", help="Poly Haven azonosítók (alapból az ASSETS és HDRIS lista)")
    ap.add_argument("--res", default="1k")
    ap.add_argument("--hdri-res", default="2k")
    args = ap.parse_args()
    models = args.assets or ASSETS
    for a in models:
        print(a)
        fetch_model(a, args.res)
    if not args.assets:
        for h in HDRIS:
            print(h)
            fetch_hdri(h, args.hdri_res)
    present = [d.name for d in DEST.iterdir() if d.is_dir() and d.name not in ("hdri", "impostors")]
    present += [f.name.rsplit("_", 1)[0] for f in (DEST / "hdri").glob("*.hdr")]
    (DEST / "README.md").write_text(
        "# Poly Haven assetek (CC0)\n\nForrás: https://polyhaven.com – licenc: CC0 1.0 "
        "(https://polyhaven.com/license). Letöltve: tools/fetch_polyhaven.py.\n\n"
        + "".join(f"- {a}: https://polyhaven.com/a/{a}\n" for a in sorted(present)),
        encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
