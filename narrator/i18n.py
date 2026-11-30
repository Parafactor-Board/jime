"""User interface language. The Hungarian text in the code is the source; translations live in
plugins/jime/lang/<code>.json as {"Hungarian text": "translation"}. A missing entry falls back to Hungarian.

    from i18n import _
    ttk.Button(frame, text=_("Szünet"))
    _("Játék: {name}").format(name=...)

The language is read once at import (narrator/settings.json "ui_language", else the launcher's KERET_LANG,
else Hungarian), so module-level tables can be translated too; changing it takes effect after a restart.
The Godot view (jime3d) reads the same files.
"""

import json
import os
from pathlib import Path

LANGUAGES = {"hu": "Magyar", "en": "English", "de": "Deutsch", "fr": "Français", "es": "Español",
             "it": "Italiano", "pl": "Polski"}
LANG_DIR = Path(__file__).resolve().parent.parent / "lang"
SETTINGS_FILE = Path(__file__).resolve().parent / "settings.json"

_catalogs = {}


def default_language():
    code = os.environ.get("KERET_LANG", "")
    return code if code in LANGUAGES else "hu"


def _initial_language():
    try:
        code = json.loads(SETTINGS_FILE.read_text(encoding="utf-8")).get("ui_language", "")
    except (OSError, ValueError):
        code = ""
    return code if code in LANGUAGES else default_language()


_current = _initial_language()


def language():
    return _current


def set_language(code):
    global _current
    _current = code if code in LANGUAGES else "hu"


def catalog(code):
    if code not in _catalogs:
        path = LANG_DIR / f"{code}.json"
        try:
            data = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
        except (OSError, ValueError):
            data = {}
        _catalogs[code] = {k: v for k, v in data.items() if isinstance(v, str) and v}
    return _catalogs[code]


def _(text, lang=None):
    code = lang or _current
    if code == "hu":
        return text
    return catalog(code).get(text, text)
