"""Lists the translatable texts and checks the language files.

    python tools/i18n_keys.py            # missing / unused entries per language file
    python tools/i18n_keys.py --update   # adds the missing keys (empty = stays Hungarian), keeps the rest

Sources: _("...") / i18n._("...") in narrator/*.py, tools/status.py, tools/prepare_assets.py and tools/deps.py
(and ORDINALS of jime_narrator.py), tr("...") in jime3d/scripts/*.gd -> lang/<code>.json;
_("...") in the launcher (core/*.py) plus INSTALLER_TEXTS (core/setup.ps1, core/indito/Indito.cs)
-> core/lang/<code>.json.
"""

import argparse
import ast
import json
import re
from pathlib import Path

PLUGIN = Path(__file__).resolve().parent.parent
CORE = PLUGIN.parents[1] / "core"
LANGS = ["en", "de", "fr", "es", "it", "pl"]
_GD_TR = re.compile(r'\btr\("((?:[^"\\]|\\.)*)"\)')
GD_RUNTIME = ["kézi", "játék", "hatszögek"]   # tile_builder.gd pad_source, shown through tr() in overlay.gd
# core/setup.ps1 and core/indito/Indito.cs show these; the Hungarian text is the key, as in the Python sources.
INSTALLER_TEXTS = [
    "Hiányzik: {path}\n\nAz exe a keretprogram gyökerében legyen (a core mappa mellett).",
    "Első indítás: ebben a mappában még nincs telepítve a futtatókörnyezet (Python 3.12 és a szükséges csomagok).\n\nTelepítsem most? Internetkapcsolat kell, pár percig tart.",
    "A futtatókörnyezet telepítése nem sikerült.\n\nKézzel: powershell -ExecutionPolicy Bypass -File core\\setup.ps1",
    "Nem sikerült elindítani: {error}",
    "Nem sikerült elindítani a telepítőt: {error}",
    "Nincs telepítve Python {ver}, enélkül a ParaFactor Board nem indul.\n\nTelepítsem most? Csak erre a felhasználóra kerül fel, rendszergazda jog nem kell.",
    "Python {ver} nélkül nem indul. Kézi telepítés: https://www.python.org/downloads/",
    "Python {ver} telepítése (winget)...",
    "A winget nem járt sikerrel, letöltés a python.org-ról...",
    "Letöltés: {url}",
    "Python {ver} telepítése...",
    "A Python telepítő hibával állt le (kód: {code})",
    "A Python {ver} telepítés után sem található",
    "== ParaFactor Board: futtatókörnyezet ({path})",
    "Közös .venv létrehozása ({python})...",
    "A .venv nem jött létre",
    "Csomagok telepítése...",
    "Kész.",
    "HIBA: {error}",
]


def python_keys(path):
    keys = []
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and node.args and isinstance(node.args[0], ast.Constant) \
                and isinstance(node.args[0].value, str):
            f = node.func
            name = f.id if isinstance(f, ast.Name) else f.attr if isinstance(f, ast.Attribute) else ""
            if name == "_":
                keys.append(node.args[0].value)
        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id in ("ORDINALS", "PRON_FILTERS")
                                                for t in node.targets):
            keys.extend(e.value for e in node.value.elts if isinstance(e, ast.Constant))
    return keys


def gd_keys(path):
    return [bytes(m.group(1), "utf-8").decode("unicode_escape").encode("latin-1").decode("utf-8")
            for m in _GD_TR.finditer(path.read_text(encoding="utf-8"))]


def targets():
    plugin = []
    for f in sorted((PLUGIN / "narrator").glob("*.py")):
        if not f.name.startswith("test_"):
            plugin += python_keys(f)
    for name in ("status.py", "prepare_assets.py", "deps.py"):
        plugin += python_keys(PLUGIN / "tools" / name)
    for f in sorted((PLUGIN / "jime3d" / "scripts").glob("*.gd")):
        plugin += gd_keys(f)
    plugin += GD_RUNTIME
    core = []
    for f in sorted(CORE.glob("*.py")):
        if not f.name.startswith("test_"):
            core += python_keys(f)
    core += INSTALLER_TEXTS
    return {PLUGIN / "lang": list(dict.fromkeys(plugin)), CORE / "lang": list(dict.fromkeys(core))}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--update", action="store_true")
    ap.add_argument("--dump", help="write the keys of every target into this JSON file")
    args = ap.parse_args()
    found = targets()
    if args.dump:
        Path(args.dump).write_text(json.dumps({str(k): v for k, v in found.items()}, ensure_ascii=False, indent=1),
                                   encoding="utf-8")
    for folder, keys in found.items():
        print(f"{folder}: {len(keys)} szöveg")
        for code in LANGS:
            path = folder / f"{code}.json"
            data = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
            missing = [k for k in keys if not data.get(k)]
            unused = [k for k in data if k not in keys]
            print(f"  {code}: hiányzik {len(missing)}, nem használt {len(unused)}")
            for k in unused:
                print(f"     nem használt: {k[:70]!r}")
            if args.update and missing:
                folder.mkdir(exist_ok=True)
                merged = {k: data.get(k, "") for k in keys} | {k: v for k, v in data.items() if k not in keys}
                path.write_text(json.dumps(merged, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
