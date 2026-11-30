"""Dombormű-lapok sorozatgyártása videóval, átnézésre.

Laponként: layout a lapképből -> automatikus maszk -> anyagtérkép -> dombormű (az iránytű, a lapkód és az
ikonok maguktól síkban) -> jime3d/tiles/<kód>/tile.json (ha még nincs; meglévőt nem ír felül) -> saját
kamera-kalibráció -> 1920 × 1080-as videó: downloads/videos/<kód>.mp4 és egy állókép <kód>.png.
A jime3d/calibration.json nem változik. A képkockák egyetlen ideiglenes mappában íródnak felül.

    python tools/batch_relief.py 100A 100B ...
    python tools/batch_relief.py --from 100A --count 10
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
PY = sys.executable
BASE = Path(os.environ.get("KERET_ROOT") or ROOT.parents[1])   # a keretprogram gyökere: közös .venv és .godot-bin
GODOT = BASE / ".godot-bin" / "Godot_v4.7.2-stable_win64_console.exe"
TILES = ROOT / "data" / "tiles"
VIDEOS = ROOT / "downloads" / "videos"
FRAMES = VIDEOS / "_frames"
CALIB = VIDEOS / "calib"
FPS, SECONDS, WARMUP = 30, 10, 30
WATER_MIN = 0.01          # ekkora vízarány fölött kap a lap vizet


def run(args: list[str], cwd: Path = ROOT) -> str:
    p = subprocess.run(args, cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    out = (p.stdout or "") + (p.stderr or "")
    if p.returncode != 0:
        raise RuntimeError(f"{Path(args[1]).name if len(args) > 1 else args[0]}: kilépési kód {p.returncode}\n{out[-800:]}")
    return out


def water_ratio(code: str) -> float:
    for name in ("masks", "masks_auto"):
        p = TILES / name / f"{code}.png"
        if p.is_file():
            r = np.asarray(Image.open(p).convert("RGB").getchannel("R"), np.float32) / 255
            a = np.asarray(Image.open(TILES / f"Tile{code}.png").convert("RGBA").getchannel("A")) > 127
            return float((r[a] > 0.5).mean())
    return 0.0


def write_manifest(code: str, water: bool) -> bool:
    d = ROOT / "jime3d" / "tiles" / code
    f = d / "tile.json"
    if f.is_file():
        return False
    d.mkdir(parents=True, exist_ok=True)
    manifest = {
        "note": f"Sorozatban készült dombormű-lap (tools/batch_relief.py). Magasság: tools/height.py {code} --relief; "
                "az iránytű, a lapkód és a felismert ikonok maguktól síkban maradnak. Layout a lapképből: "
                f"tools/layout_from_image.py {code}.",
        "style": "relief",
        "height_map": f"tiles/relief/{code}.png",
        "water": water,
        "relief_amplitude": 0.45,
        "river_depth": 0.14,
        "grid_steps": 28,
        "skirt_depth": 0.25,
    }
    f.write_text(json.dumps(manifest, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return True


def render(code: str) -> Path:
    import imageio_ffmpeg
    CALIB.mkdir(parents=True, exist_ok=True)
    FRAMES.mkdir(parents=True, exist_ok=True)
    calib = CALIB / f"{code}.json"
    shutil.copyfile(ROOT / "jime3d" / "calibration.json", calib)
    frames = WARMUP + FPS * SECONDS
    for attempt in range(3):                    # a Godot ritkán néhány kocka után hibaüzenet nélkül kilép
        for old in FRAMES.glob("f*.png"):       # különben az előző lap kockáiból lenne videó
            old.unlink()
        out = run([str(GODOT), "--path", str(ROOT / "jime3d"), "--fixed-fps", str(FPS), "--quit-after", str(frames + 2),
                   "--", f"--layout={(ROOT / 'data' / '3d' / f'layout_{code}.json').as_posix()}",
                   f"--calibration={calib.as_posix()}", "--fit-calibration",
                   f"--render-frames={FRAMES.as_posix()}", "--render-size=1920x1080"])
        errors = [l for l in out.splitlines() if "ERROR" in l or "SCRIPT" in l]
        if errors:
            raise RuntimeError("Godot: " + " | ".join(errors[:3]))
        written = len(list(FRAMES.glob("f*.png")))
        if written >= frames:
            break
    else:
        raise RuntimeError(f"Godot: háromszor is csak {written} képkocka készült a {frames}-ből\n{out[-800:]}")
    ff = imageio_ffmpeg.get_ffmpeg_exe()
    mp4 = VIDEOS / f"{code}.mp4"
    run([ff, "-y", "-loglevel", "error", "-framerate", str(FPS), "-start_number", str(WARMUP),
         "-i", str(FRAMES / "f%05d.png"), "-frames:v", str(FPS * SECONDS), "-c:v", "libx264", "-crf", "16",
         "-preset", "slow", "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(mp4)])
    Image.open(FRAMES / f"f{WARMUP + FPS * 3:05d}.png").convert("RGB").save(VIDEOS / f"{code}.png")
    return mp4


def process(code: str) -> dict:
    t = time.time()
    info: dict = {"code": code}
    out = run([PY, "tools/layout_from_image.py", code])
    info["layout"] = out.splitlines()[0].split(" -> ")[0]
    mask_manual = (TILES / "masks" / f"{code}.png").is_file()
    run([PY, "tools/prepare_tile_assets.py", code])
    run([PY, "tools/make_material_map.py", code])
    out = run([PY, "tools/height.py", code, "--relief", "--reuse"])
    info["flat"] = [l.strip()[5:] for l in out.splitlines() if l.strip().startswith("sík:")]
    info["water"] = round(water_ratio(code), 3)
    info["new_manifest"] = write_manifest(code, info["water"] > WATER_MIN)
    info["manual_mask"] = mask_manual
    info["video"] = str(render(code))
    info["seconds"] = round(time.time() - t)
    return info


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("codes", nargs="*")
    ap.add_argument("--from", dest="start")
    ap.add_argument("--count", type=int, default=10)
    args = ap.parse_args()
    codes = args.codes
    if args.start:
        all_codes = sorted(p.stem[4:] for p in TILES.glob("Tile*.png"))
        i = all_codes.index(args.start)
        codes = all_codes[i:i + args.count]
    VIDEOS.mkdir(parents=True, exist_ok=True)
    log = VIDEOS / "batch_log.jsonl"
    for code in codes:
        try:
            info = process(code)
            print(f"{code}: kész, {info['seconds']} s, víz {info['water']}, sík: {'; '.join(info['flat'])}", flush=True)
        except Exception as e:  # a sorozat menjen tovább, a hiba a naplóba kerül
            info = {"code": code, "error": str(e)}
            print(f"{code}: HIBA – {e}", flush=True)
        with log.open("a", encoding="utf-8") as f:
            f.write(json.dumps(info, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    main()
