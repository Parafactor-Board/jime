# JiME plugin for ParaFactor Board

A companion for the digital app of *The Lord of the Rings: Journeys in Middle-earth* (Steam), running as a plugin of [ParaFactor Board](https://github.com/Parafactor-Board/board).

- **Companion (Útitárs):** reads the game's texts aloud (narration, character speech with a separate voice per character type, instructions, choices) in 7 languages, with several speech backends (own XTTS server, Piper, Windows voices, OpenAI-compatible servers, cloud services).
- **Live 2D map** of the explored tiles, optionally on a separate monitor.
- **Animated 3D map** (Godot 4) with a calibrated camera for a table monitor and optional live tokens. Toggle the tokens under **Map → Appearance** without changing the 2D map or battle board.
- **Battle board** for battleboard adventures.

The game reports its state through a small BepInEx mod (`JimeBridge`), which writes events to a JSONL file that the Companion and the maps follow.

## Installation

1. In [ParaFactor Board](https://github.com/Parafactor-Board/board), choose **Install games…** and install **Journeys in Middle-earth**. For development, clone the repository into the launcher's data folder instead:
   ```powershell
   git clone https://github.com/Parafactor-Board/jime.git plugins\jime
   ```
2. The launcher installs the packages listed in `requirements.txt` into its shared Python environment when you first start a plugin action.
3. In the launcher, press **Install mod** on the JiME card (`install_bridge.ps1`). It finds the game in your Steam libraries (or use `-GameDir "<folder>"`), downloads and unpacks BepInEx 5.4.23.3 (x86) if it is missing, and copies `JimeBridge\JimeBridge.dll` into `BepInEx\plugins`. The game must not be running.
4. Press **Game data (2D)** once (`tools/prepare_assets.py --2d`, see below). The 2D map needs it; the Companion's narration works without it. For the animated 3D map press **Game data (3D)** as well.
5. **Companion** starts the narrator and the data collector, **Start game** starts the game through Steam.

Under the buttons the launcher shows what is ready (`tools/status.py`): whether the mod in the game is this plugin's `JimeBridge.dll` (installed version, or "update needed: old → new"), and what the 2D and 3D game data still miss.

## XTTS streaming

The Companion can start playing the first sentence while the XTTS server is still generating audio. Older servers and lines with voice effects continue to use WAV playback.

If you host the included server, check that your GPU and driver support the new CUDA 13.0 image. Run `docker compose up -d --build` in `tts-server/` on the server machine, then reconnect the Companion. A streaming server reports `"pcm_stream": true` at `/health`.

## Moving to another computer

With ParaFactor Board 26.12.20001 or later, close the game and Companion and click **Export…** on the game card. Install the plugin on the other computer and use **Import…** to load your ZIP. The launcher backs up and replaces matching files and databases rather than merging them.

Keep your archive private: it may include game assets, narration history and voice samples. API keys and passwords are not exported. The Steam game, mod and Godot runtime are installed separately.

## Game data

The game's art is copyrighted, so neither it nor the images made from it are in this repository. The two **Game data** buttons make them on your machine from your installed copy of the game (found in your Steam libraries, or set `JIME_GAME_DIR` to the game folder):

- **2D** (`--2d`, a few minutes): exports the tile, map and token images and the battle board (with the 2D terrain pieces) from the game files.
- **3D** (a bit over an hour): makes the 2D data first if it is missing, then imports the Godot project, renders the 3D battle board from above, downloads the depth model (`onnx-community/depth-anything-v2-small` from Hugging Face, 94 MB, checked by SHA-256) and makes the per-tile layouts, automatic masks, material maps and relief maps (about 40 seconds per tile, 120 tiles).

Both only make what is missing, so they can be closed and started again later. `--force` remakes everything, `python tools/prepare_assets.py 100A 403B` only the given tiles.

## What is not in this repository

This repository contains only the code, the documentation and hand-made assets of this project (hand-painted masks, height sketches, tree and sway marks, per-tile settings). Not included:

| Missing | How to get it |
|---|---|
| Tile, map and token images, battle board models (copyrighted game assets), and the masks, material and relief maps made from them | **Game data (2D)** and **(3D)** (`tools/prepare_assets.py`) |
| Piper voices (`voices/`) | download e.g. `hu_HU-anna-medium.onnx` and its `.onnx.json` from the Piper voice repository |
| Depth model (`data/models/depth_anything_v2_small.onnx`) | downloaded by **Game data (3D)** |
| Kenney Nature Kit (`jime3d/thirdparty/kenney_nature/`) | CC0, from kenney.nl; without it the 3D map uses simple placeholder trees |
| Settings (`narrator/settings.json`) | created by the Companion on first save |
| Speech server addresses and keys | entered in the launcher's **Services…** window (`userdata/services.json`, shared by every game) |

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
