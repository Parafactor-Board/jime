"""The launcher's status lines under the JiME card's buttons (plugin.json "status"): is the mod installed in the
game with this plugin's version, and is the 2D / 3D game data ready (tools/prepare_assets.py). Prints

    {"<action id>": {"state": "ok" | "warn" | "error", "text": "..."}}

as JSON, in the launcher's language (KERET_LANG). It only looks at files, so it takes well under a second.

    python tools/status.py
"""

import hashlib
import json
import sys
from pathlib import Path

TOOLS = Path(__file__).resolve().parent
ROOT = TOOLS.parent
sys.path.insert(0, str(TOOLS))
sys.path.insert(0, str(ROOT / "narrator"))
import prepare_assets as pa  # noqa: E402
from game_path import game_dir  # noqa: E402
from i18n import _  # noqa: E402

BRIDGE = ROOT / "JimeBridge" / "JimeBridge.dll"
BRIDGE_GUID = b"hu.gyuruk.jimebridge"
STEP_NAMES = {"lapképek": _("lapképek"), "térkép háttér és köd": _("térkép háttér és köd"), "tokenek": _("tokenek"),
              "3D csatatér": _("3D csatatér"), "Godot projekt importálása": _("Godot projekt importálása"),
              "csatatér felülnézetből": _("csatatér felülnézetből")}


def bridge_version(dll: Path) -> str:
    """The version of [BepInPlugin(guid, name, version)]: the attribute's arguments are length-prefixed UTF-8
    strings in the assembly's blob heap, right after each other; '' if the file has none."""
    try:
        data = dll.read_bytes()
    except OSError:
        return ""
    i = data.find(bytes([len(BRIDGE_GUID)]) + BRIDGE_GUID)
    if i < 0:
        return ""
    try:
        pos = i + 1 + len(BRIDGE_GUID)
        pos += 1 + data[pos]   # the plugin name
        return data[pos + 1:pos + 1 + data[pos]].decode("ascii")
    except (IndexError, UnicodeDecodeError):
        return ""


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def mod_status() -> tuple[str, str]:
    try:
        game = game_dir()
    except FileNotFoundError:
        return "error", _("A játék nem található")
    installed = game / "BepInEx" / "plugins" / "JimeBridge.dll"
    if not (game / "BepInEx" / "core" / "BepInEx.dll").is_file() or not installed.is_file():
        return "warn", _("Nincs telepítve")
    new = bridge_version(BRIDGE) or "?"
    if sha256(installed) == sha256(BRIDGE):
        return "ok", _("Telepítve: {v}").format(v=new)
    return "warn", _("Frissíteni kell: {old} → {new}").format(old=bridge_version(installed) or "?", new=new)


def missing_steps(codes: list[str], part: str) -> list[str]:
    return [STEP_NAMES.get(name, name) for name, p, needed, _cmd in pa.game_steps(codes, False) if p == part and needed]


def data_2d_status(codes: list[str]) -> tuple[str, str]:
    missing = missing_steps(codes, "2d")
    if missing:
        return "warn", _("Hiányzik: {items}").format(items=", ".join(missing))
    return "ok", _("Megvan")


def data_3d_status(codes: list[str]) -> tuple[str, str]:
    if not pa.godot_ready():
        return "warn", _("Nincs Godot. A Játékadatok (3D) letölti ({mb} MB).").format(mb=86)
    done = len(pa.tiles_done(codes))
    if done < len(codes):
        return "warn", _("{done}/{n} lapka kész").format(done=done, n=len(codes))
    missing = missing_steps(codes, "2d") + missing_steps(codes, "3d")
    if not pa.MODEL.is_file():
        missing.append(_("mélységbecslő modell"))
    if missing:
        return "warn", _("Hiányzik: {items}").format(items=", ".join(missing))
    return "ok", _("Megvan ({n} lapka)").format(n=len(codes))


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    codes = pa.tile_codes()
    checks = {"install": mod_status, "assets2d": lambda: data_2d_status(codes), "assets3d": lambda: data_3d_status(codes)}
    out = {}
    for action, check in checks.items():
        try:
            state, text = check()
        except Exception as e:   # one broken check must not hide the others
            state, text = "error", str(e).splitlines()[0] if str(e) else type(e).__name__
        out[action] = {"state": state, "text": text}
    print(json.dumps(out, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
