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
import ssl
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "narrator"))
from i18n import _  # noqa: E402
PY = sys.executable
BASE = Path(os.environ.get("KERET_ROOT") or ROOT.parents[1])   # the launcher root: shared .venv and .godot-bin
GODOT = BASE / ".godot-bin" / "Godot_v4.7.2-stable_win64_console.exe"
GODOT_MAIN = GODOT.with_name("Godot_v4.7.2-stable_win64.exe")   # the console exe is a stub that starts this one
DATA = ROOT / "data"
TILES = DATA / "tiles"
MODEL = DATA / "models" / "depth_anything_v2_small.onnx"
MODEL_URL = "https://huggingface.co/onnx-community/depth-anything-v2-small/resolve/main/onnx/model.onnx"
MODEL_SHA256 = "afb6a5c28f3b6bf1618c6e43f02073ef9dfdc70e937502d51603e57b0a1df10c"
GODOT_URL = "https://github.com/godotengine/godot/releases/download/4.7.2-stable/Godot_v4.7.2-stable_win64.exe.zip"
GODOT_SHA512 = ("83decd58fdf67b9d657958a1ae6bf1929c20785315a81effe245874cdc57acb7"
                "09bf868e00778a96984338c1b29dafdb453c6847747694621c6ecf5da2259993")   # the release's SHA512-SUMS.txt


def run(args: list[str], cwd: Path = ROOT) -> str:
    p = subprocess.run(args, cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    out = (p.stdout or "") + (p.stderr or "")
    if p.returncode != 0:
        raise RuntimeError(_("{cmd}: kilépési kód {code}").format(
            cmd=" ".join(str(a) for a in args[1:3]), code=p.returncode) + "\n" + out[-800:])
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


def ssl_context() -> ssl.SSLContext:
    """HTTPS checked through Windows (truststore): a fresh Windows downloads a missing root certificate only when
    Windows itself checks, Python's own check fails there with CERTIFICATE_VERIFY_FAILED."""
    try:
        import truststore
    except ImportError:
        return ssl.create_default_context()
    return truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)


def download(url: str, dest: Path, algorithm: str, expected: str) -> None:
    """To dest through a .part file, only if the checksum matches."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_name(dest.name + ".part")
    digest = hashlib.new(algorithm)
    req = urllib.request.Request(url, headers={"User-Agent": "ParaFactor-Board"})
    with urllib.request.urlopen(req, timeout=60, context=ssl_context()) as r, open(part, "wb") as out:
        total, done = int(r.headers.get("Content-Length") or 0), 0
        while chunk := r.read(1 << 20):
            out.write(chunk)
            digest.update(chunk)
            done += len(chunk)
            print(f"\r  {done >> 20} / {total >> 20} MB", end="", flush=True)
    print()
    if digest.hexdigest() != expected:
        part.unlink()
        raise RuntimeError(_("a letöltött fájl ellenőrzőösszege nem egyezik: {url}").format(url=url))
    part.replace(dest)


def download_model() -> None:
    download(MODEL_URL, MODEL, "sha256", MODEL_SHA256)


def godot_ready() -> bool:
    """Both exes. The console file is a small stub; alone it exits because the real exe next to it is missing,
    and Windows reports that as 'the system cannot find the file'."""
    try:
        return GODOT.is_file() and GODOT_MAIN.is_file() and GODOT_MAIN.stat().st_size > 1_000_000
    except OSError:
        return False


def download_godot() -> None:
    """The portable Godot into the launcher's shared .godot-bin (the zip has the normal and the console exe)."""
    import tempfile
    import zipfile
    with tempfile.TemporaryDirectory() as tmp:
        zip_path = Path(tmp) / "godot.zip"
        download(GODOT_URL, zip_path, "sha512", GODOT_SHA512)
        GODOT.parent.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(zip_path) as z:
            for info in z.infolist():
                name = Path(info.filename).name
                if name.lower().endswith(".exe"):
                    with z.open(info) as src, open(GODOT.parent / name, "wb") as out:
                        while chunk := src.read(1 << 20):
                            out.write(chunk)
    if not GODOT.is_file():
        raise RuntimeError(_("a Godot zip-ben nincs {name}").format(name=GODOT.name))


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

    print(_("== Játékadatok előkészítése (2D, a telepített játékból)") if args.only_2d
          else _("== Játékadatok előkészítése (2D és 3D, a telepített játékból)"))
    sys.path.insert(0, str(ROOT / "tools"))
    from deps import ensure
    try:
        ensure("UnityPy", "numpy", "Pillow", "onnxruntime")
    except SystemExit as e:
        errors.append(str(e))
        print(f"  {_('HIBA')} – {e}")
        return finish(errors, args.no_pause)
    godot_ok = godot_ready()
    if not args.only_2d and not godot_ok:
        print(_("== Godot 4.7.2 letöltése ({mb} MB) ide: {path}").format(mb=86, path=GODOT.parent), flush=True)
        try:
            download_godot()
        except (OSError, RuntimeError) as e:
            errors.append(f"Godot: {e}")
            print(f"  {_('HIBA')} – {e}")
        godot_ok = godot_ready()
        if not godot_ok and not any(err.startswith("Godot:") for err in errors):
            errors.append("Godot: " + _("kihagyva, nincs Godot"))
    for name, part, needed, cmd in game_steps(codes, args.force):
        if args.only_2d and part != "2d":
            continue
        if not needed:
            print(f"  {_(name)}: {_('megvan')}")
            continue
        if part == "3d" and cmd and Path(cmd[0]).name.startswith("Godot_") and not godot_ok:
            print(f"  {_(name)}: {_('kihagyva, nincs Godot')}", flush=True)
            continue
        print(f"  {_(name)}…", flush=True)
        try:
            run(cmd)
        except (RuntimeError, OSError) as e:
            errors.append(f"{_(name)}: {e}")
            print(f"  {_(name)}: {_('HIBA')} – {e}")
            if name == "lapképek":   # without the tile art nothing below can be made
                return finish(errors, args.no_pause)
    if args.only_2d:
        return finish(errors, args.no_pause)

    if not MODEL.is_file():
        print(_("== Mélységbecslő modell letöltése ({mb} MB)").format(mb=99))
        try:
            download_model()
        except (OSError, RuntimeError) as e:
            errors.append(f"{_('mélységbecslő modell')}: {e}")
            print(f"  {_('HIBA')} – {e}")

    done = set(tiles_done(codes))
    todo = [c for c in codes if args.force or c not in done]
    print(_("== Lapok: {done} kész, {left} van hátra").format(done=len(codes) - len(todo), left=len(todo)))
    started = time.time()
    for i, code in enumerate(todo, 1):
        t = time.time()
        try:
            if not (TILES / f"Tile{code}.png").is_file():
                raise RuntimeError(_("nincs lapkép"))
            for name, out, cmd in tile_steps(code, args.force):
                if args.force or not out.is_file():
                    if name == "dombormű" and not MODEL.is_file():
                        raise RuntimeError(_("nincs mélységbecslő modell"))
                    run(cmd)
            left = (time.time() - started) / i * (len(todo) - i)
            print(f"  [{i}/{len(todo)}] {code}: " + _("kész, {sec} s (hátra kb. {min} perc)").format(
                sec=f"{time.time() - t:.0f}", min=f"{left / 60:.0f}"), flush=True)
        except (RuntimeError, OSError) as e:
            errors.append(f"{code}: {e}")
            print(f"  [{i}/{len(todo)}] {code}: {_('HIBA')} – {str(e).splitlines()[0]}", flush=True)
    return finish(errors, args.no_pause)


def finish(errors: list[str], no_pause: bool) -> int:
    if errors:
        print("\n" + _("{n} hiba:").format(n=len(errors)))
        for e in errors:
            print("  - " + e.splitlines()[0])
    else:
        print("\n" + _("Kész, minden adat megvan."))
    if not no_pause and sys.stdin and sys.stdin.isatty():
        input(_("Enter: bezárás") + " ")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
