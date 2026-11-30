"""Where the game is installed: the JIME_GAME_DIR environment variable, otherwise the Steam libraries
(registry + steamapps/libraryfolders.vdf, like install_bridge.ps1).

    from game_path import game_data
    game_data() / "sharedassets3.assets"
"""

import os
import re
from functools import lru_cache
from pathlib import Path

GAME_FOLDER = "Journeys in Middle-earth"
DEFAULT_STEAM = Path(r"C:\Program Files (x86)\Steam")


def _steam_libraries():
    libs = []
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as key:
            steam = Path(winreg.QueryValueEx(key, "SteamPath")[0])
        libs.append(steam)
        vdf = steam / "steamapps" / "libraryfolders.vdf"
        if vdf.is_file():
            text = vdf.read_text(encoding="utf-8", errors="replace")
            libs += [Path(p.replace("\\\\", "\\")) for p in re.findall(r'"path"\s+"([^"]+)"', text)]
    except OSError:
        pass
    return libs + [DEFAULT_STEAM]


@lru_cache(maxsize=1)
def game_dir() -> Path:
    if os.environ.get("JIME_GAME_DIR"):
        candidates = [Path(os.environ["JIME_GAME_DIR"])]
    else:
        candidates = [lib / "steamapps" / "common" / GAME_FOLDER for lib in _steam_libraries()]
    for d in candidates:
        if (d / "JiME.exe").is_file():
            return d
    raise FileNotFoundError("A játék (JiME.exe) nem található a Steam könyvtáraiban; "
                            "add meg a mappáját a JIME_GAME_DIR környezeti változóban.")


def game_data() -> Path:
    return game_dir() / "JiME_Data"
