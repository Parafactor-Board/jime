"""The plugin's Python packages (requirements.txt), installed into the current interpreter when one of them
is missing. The launcher does the same before an action (core/plugin_env.py). A tool that imports them calls
ensure() first, so a missing package is installed instead of ending in ModuleNotFoundError — also when the
tool is started on its own, or by a launcher that did not install them yet.
"""
from __future__ import annotations

import importlib.metadata
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REQUIREMENTS = ROOT / "requirements.txt"


def requirement_names(text: str) -> list[str]:
    names = []
    for line in text.splitlines():
        line = line.split("#", 1)[0].strip()
        if not line or line.startswith("-"):
            continue
        name = re.split(r"[\s<>=!~;\[]", line, maxsplit=1)[0]
        if name:
            names.append(name)
    return names


def missing(names: list[str]) -> list[str]:
    out = []
    for name in names:
        try:
            importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError:
            out.append(name)
    return out


def ensure(*names: str) -> None:
    """Install requirements.txt (or, without that file, the given distribution names) when something is missing."""
    if names:
        needed = list(names)
    elif REQUIREMENTS.is_file():
        needed = requirement_names(REQUIREMENTS.read_text(encoding="utf-8"))
    else:
        return
    absent = missing(needed)
    if not absent:
        return
    if REQUIREMENTS.is_file():
        cmd = [sys.executable, "-m", "pip", "install", "--disable-pip-version-check", "-r", str(REQUIREMENTS)]
        label = str(REQUIREMENTS)
    else:
        cmd = [sys.executable, "-m", "pip", "install", "--disable-pip-version-check", *absent]
        label = " ".join(absent)
    sys.path.insert(0, str(ROOT / "narrator"))
    from i18n import _  # noqa: E402
    print(_("== Hiányzó Python-csomag ({names}), telepítés: {label}").format(
        names=", ".join(absent), label=label), flush=True)
    if subprocess.call(cmd) != 0:
        raise SystemExit(_("A csomagok telepítése nem sikerült (van internetkapcsolat?)."))
    still = missing(absent)
    if still:
        raise SystemExit(_("Telepítés után is hiányzik: {names}").format(names=", ".join(still)))
