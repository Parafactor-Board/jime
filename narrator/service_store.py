"""Keys and addresses of the voice services, from the launcher's shared store.

They are entered once for every game in the launcher's Services… window (plugin.json "services") and live in
userdata/services.json under the launcher's data folder. The narrator only reads them, each time it needs one,
so a change in the launcher reaches a running narrator without a restart.
"""

import json
import os
from pathlib import Path

BASE = Path(os.environ.get("KERET_ROOT") or Path(__file__).resolve().parents[3])
STORE = BASE / "userdata" / "services.json"
SHARED = ("url", "key", "region")   # the fields that are the launcher's, never saved with the narrator's settings


def value(service, field, default=""):
    """A missing or unreadable entry is simply not set."""
    try:
        found = json.loads(STORE.read_text(encoding="utf-8"))[service][field]
    except (OSError, ValueError, LookupError, TypeError):
        return default
    return found.strip() or default if isinstance(found, str) else default
