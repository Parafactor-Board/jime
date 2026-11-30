# JiME plugin for ParaFactor Board

A companion for the digital app of *The Lord of the Rings: Journeys in Middle-earth* (Steam), running as a plugin of [ParaFactor Board](https://github.com/Parafactor-Board/board).

- **Companion (Útitárs):** reads the game's texts aloud (narration, character speech with a separate voice per character type, instructions, choices) in 7 languages, with several speech backends (own XTTS server, Piper, Windows voices, OpenAI-compatible servers, cloud services).
- **Live 2D map** of the explored tiles, optionally on a separate monitor.
- **Animated 3D map** (Godot 4) with a fixed, calibrated camera for a table monitor with physical miniatures.
- **Battle board** for battleboard adventures.

The game reports its state through a small BepInEx mod (`JimeBridge`), which writes events to a JSONL file that the Companion and the maps follow.

## Installation

1. Install [ParaFactor Board](https://github.com/Parafactor-Board/board) and clone this repository into its `plugins/jime/` folder:
   ```powershell
   git clone https://github.com/Parafactor-Board/jime.git plugins\jime
   ```
2. Python packages in the shared `.venv`: `numpy Pillow requests UnityPy onnxruntime customtkinter`.
3. In the launcher, press **Install mod** on the JiME card (`install_bridge.ps1`). It finds the game in your Steam libraries (or use `-GameDir "<folder>"`), downloads and unpacks BepInEx 5.4.23.3 (x86) if it is missing, and copies `JimeBridge\JimeBridge.dll` into `BepInEx\plugins`. The game must not be running.
4. **Companion** starts the narrator and the data collector, **Start game** starts the game through Steam.

## What is not in this repository

This repository contains only the code, the documentation and assets made for this project (masks, material and relief maps of the tiles). Not included:

| Missing | How to get it |
|---|---|
| Tile, map and token images, battle board models (copyrighted game assets) | export them from your own installed copy: `tools/find_tile_art.py --export`, `tools/find_map_art.py`, `tools/find_token_art.py --export`, `tools/export_battle_3d.py` |
| Piper voices (`voices/`) | download e.g. `hu_HU-anna-medium.onnx` and its `.onnx.json` from the Piper voice repository |
| Depth model (`data/models/depth_anything_v2_small.onnx`) | ONNX export of Depth Anything V2 Small; only needed to regenerate relief maps |
| Kenney Nature Kit (`jime3d/thirdparty/kenney_nature/`) | CC0, from kenney.nl; without it the 3D map uses simple placeholder trees |
| Settings (`narrator/settings.json`) | created by the Companion on first save (speech server address and key) |

## Documentation

The detailed documentation is in Hungarian:

- [README-3D.md](README-3D.md): setup, the 3D map, calibration, tile assets, speech backends, tests
- [docs/](docs/): architecture, discovery notes, step-by-step tile creation

## Tests

```powershell
cd narrator; ..\..\..\.venv\Scripts\python.exe -m unittest; cd ..
```

## Legal

This is an unofficial fan project, not affiliated with Fantasy Flight Games or Middle-earth Enterprises. Game assets are not distributed; you need your own copy of the game.
