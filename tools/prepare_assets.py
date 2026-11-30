"""Prepares everything the plugin uses from the installed game; the public repository has none of it
(copyrighted art and the images derived from it). The launcher's "Game data (2D)" button runs it with --2d,
"Game data (3D)" without it; tools/status.py reports what is missing under the buttons.

    python tools/prepare_assets.py            # only what is missing (can be stopped and continued later)
    python tools/prepare_assets.py --2d       # only the 2D map's data (minutes instead of an hour)
    python tools/prepare_assets.py --force    # everything again
    python tools/prepare_assets.py 100A 403B  # only these tiles (the game extraction steps still run if needed)

1. 2D, from the game (tools/game_path.py finds it): tile art data/tiles/Tile<code>.png, the map backdrop and fog
   data/map/, the tokens data/tokens/, the battle map data/3d/battle/ with the 2D terrain pieces data/map/terrain/.
2. 3D: the Godot import of jime3d, the battle map's top-down sprites data/map/battle3d/, the depth model
   data/models/depth_anything_v2_small.onnx (Hugging Face, checked by SHA-256), and per tile (codes:
   jime3d/tiles/<code>/tile.json) the layout data/3d/layout_<code>.json, automatic mask data/tiles/masks_auto/,
   material map data/tiles/material/, relief data/tiles/relief/ (about 40 s per tile). It needs the 2D data,
   so the 3D run makes that first.
"""
from __future__ import annotations

import argparse
import hashlib
import os
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PY = sys.executable
BASE = Path(os.environ.get("KERET_ROOT") or ROOT.parents[1])   # the launcher root: shared .venv and .godot-bin
GODOT = BASE / ".godot-bin" / "Godot_v4.7.2-stable_win64_console.exe"
DATA = ROOT / "data"
TILES = DATA / "tiles"
MODEL = DATA / "models" / "depth_anything_v2_small.onnx"
MODEL_URL = "https://huggingface.co/onnx-community/depth-anything-v2-small/resolve/main/onnx/model.onnx"
MODEL_SHA256 = "afb6a5c28f3b6bf1618c6e43f02073ef9dfdc70e937502d51603e57b0a1df10c"


def run(args: list[str], cwd: Path = ROOT) -> str:
    p = subprocess.run(args, cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    out = (p.stdout or "") + (p.stderr or "")
    if p.returncode != 0:
        raise RuntimeError(f"{' '.join(str(a) for a in args[1:3])}: kilépési kód {p.returncode}\n{out[-800:]}")
    return out


def tile_codes() -> list[str]:
    return sorted(p.parent.name for p in (ROOT / "jime3d" / "tiles").glob("*/tile.json"))


def game_steps(codes: list[str], force: bool) -> list[tuple[str, str, bool, list[str]]]:
    """(name, "2d" | "3d", needed, command); the command runs with the shared Python or Godot."""
    missing_tiles = [c for c in codes if not (TILES / f"Tile{c}.png").is_file()]
    return [
        ("lapképek", "2d", force or bool(missing_tiles), [PY, "tools/find_tile_art.py", "--export"]),
        ("térkép háttér és köd", "2d", force or not (DATA / "map" / "middle_earth.png").is_file(), [PY, "tools/find_map_art.py"]),
        ("tokenek", "2d", force or not any((DATA / "tokens").glob("*.png")), [PY, "tools/find_token_art.py", "--export"]),
        # also the 2D terrain pieces (data/map/terrain) of the battle map
        ("3D csatatér", "2d", force or not (DATA / "3d" / "battle" / "index.json").is_file(), [PY, "tools/export_battle_3d.py"]),
        # a fresh copy has no jime3d/.godot: without the import the class_name scripts are unknown
        ("Godot projekt importálása", "3d", not (ROOT / "jime3d" / ".godot" / "global_script_class_cache.cfg").is_file(),
         [str(GODOT), "--headless", "--path", str(ROOT / "jime3d"), "--import"]),
        ("csatatér felülnézetből", "3d", force or not (DATA / "map" / "battle3d" / "index.json").is_file(),
         [str(GODOT), "--path", str(ROOT / "jime3d"), "--script", "res://tools/render_battle_sprites.gd"]),
    ]


def tiles_done(codes: list[str]) -> list[str]:
    """The tiles that have every per-tile 3D file."""
    return [c for c in codes if all(out.is_file() for _name, out, _cmd in tile_steps(c, False))]


def tile_steps(code: str, force: bool) -> list[tuple[str, Path, list[str]]]:
    return [
        ("layout", DATA / "3d" / f"layout_{code}.json", [PY, "tools/layout_from_image.py", code]),
        ("maszk", TILES / "masks_auto" / f"{code}.png", [PY, "tools/prepare_tile_assets.py", code]),
        ("anyag", TILES / "material" / f"{code}.png", [PY, "tools/make_material_map.py", code]),
        ("dombormű", TILES / "relief" / f"{code}.png", [PY, "tools/height.py", code, "--relief"] + ([] if force else ["--reuse"])),
    ]


def download_model() -> None:
    MODEL.parent.mkdir(parents=True, exist_ok=True)
    part = MODEL.with_suffix(".part")
    digest = hashlib.sha256()
    req = urllib.request.Request(MODEL_URL, headers={"User-Agent": "ParaFactor-Board"})
    with urllib.request.urlopen(req, timeout=60) as r, open(part, "wb") as out:
        total, done = int(r.headers.get("Content-Length") or 0), 0
        while chunk := r.read(1 << 20):
            out.write(chunk)
            digest.update(chunk)
            done += len(chunk)
            print(f"\r  {done >> 20} / {total >> 20} MB", end="", flush=True)
    print()
    if digest.hexdigest() != MODEL_SHA256:
        part.unlink()
        raise RuntimeError("a letöltött modell ellenőrzőösszege nem egyezik")
    part.replace(MODEL)


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("codes", nargs="*")
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--2d", dest="only_2d", action="store_true", help="only the 2D map's data")
    ap.add_argument("--no-pause", action="store_true", help="no 'press Enter' at the end")
    args = ap.parse_args()
    codes = args.codes or tile_codes()
    errors = []

    print("== Játékadatok előkészítése (" + ("2D" if args.only_2d else "2D és 3D") + ", a telepített játékból)")
    for name, part, needed, cmd in game_steps(codes, args.force):
        if args.only_2d and part != "2d":
            continue
        if not needed:
            print(f"  {name}: megvan")
            continue
        print(f"  {name}…", flush=True)
        try:
            run(cmd)
        except (RuntimeError, OSError) as e:
            errors.append(f"{name}: {e}")
            print(f"  {name}: HIBA – {e}")
            if name == "lapképek":   # without the tile art nothing below can be made
                return finish(errors, args.no_pause)
    if args.only_2d:
        return finish(errors, args.no_pause)

    if not MODEL.is_file():
        print("== Mélységbecslő modell letöltése (99 MB)")
        try:
            download_model()
        except (OSError, RuntimeError) as e:
            errors.append(f"modell: {e}")
            print(f"  HIBA – {e}")

    done = set(tiles_done(codes))
    todo = [c for c in codes if args.force or c not in done]
    print(f"== Lapok: {len(codes) - len(todo)} kész, {len(todo)} van hátra")
    started = time.time()
    for i, code in enumerate(todo, 1):
        t = time.time()
        try:
            if not (TILES / f"Tile{code}.png").is_file():
                raise RuntimeError("nincs lapkép")
            for name, out, cmd in tile_steps(code, args.force):
                if args.force or not out.is_file():
                    if name == "dombormű" and not MODEL.is_file():
                        raise RuntimeError("nincs mélységbecslő modell")
                    run(cmd)
            left = (time.time() - started) / i * (len(todo) - i)
            print(f"  [{i}/{len(todo)}] {code}: kész, {time.time() - t:.0f} s (hátra kb. {left / 60:.0f} perc)", flush=True)
        except (RuntimeError, OSError) as e:
            errors.append(f"{code}: {e}")
            print(f"  [{i}/{len(todo)}] {code}: HIBA – {str(e).splitlines()[0]}", flush=True)
    return finish(errors, args.no_pause)


def finish(errors: list[str], no_pause: bool) -> int:
    if errors:
        print(f"\n{len(errors)} hiba:")
        for e in errors:
            print("  - " + e.splitlines()[0])
    else:
        print("\nKész, minden adat megvan.")
    if not no_pause and sys.stdin and sys.stdin.isatty():
        input("Enter: bezárás ")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
