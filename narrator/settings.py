"""Narrator settings shared by the engine and the GUI; persisted to narrator/settings.json."""

import json
import threading
from dataclasses import asdict, dataclass, field
from pathlib import Path

from service_store import SHARED

SETTINGS_FILE = Path(__file__).resolve().parent / "settings.json"
DEFAULT_EVENTS_DIR = r"C:\Program Files (x86)\Steam\steamapps\common\Journeys in Middle-earth\BepInEx\jime_events"


@dataclass
class Settings:
    events_dir: str = DEFAULT_EVENTS_DIR
    narrator_voice: str = "narrator"
    speech_voice: str = "narrator_1"
    volume: float = 1.0          # 0..1.5; above 1.0 the samples are amplified
    speed: float = 1.0           # XTTS speed, 0.7..1.3
    paused: bool = False
    cast: bool = True            # separate voice per character type
    read_narration: bool = True
    read_speech: bool = True
    read_instruction: bool = True
    read_choices: bool = True
    read_objectives: bool = False
    pronounce: bool = True         # rewrite foreign names by kiejtes.json / automatic suggestion
    drop_speech_tags: bool = True  # skip a bare 'mondja az őr.' after speech, the voice change already shows it
    ui_language: str = ""          # i18n.LANGUAGES code; empty = the launcher's KERET_LANG, else Hungarian (restart)
    appearance: str = "dark"       # CustomTkinter: "dark", "light" or "system"
    narration_language: str = "auto"  # language of the read-out text: "auto" (detected from the game text) or a code
    map_window: bool = False       # test feature: live map in its own window
    map_style: str = "3d"          # "3d": animated relief tiles (Godot, jime3d) in the map window; "2d": plain 2D drawing
    map_quality_3d: str = "balanced"  # fast / balanced (Mobile) / high (Forward+)
    map_fps_3d: bool = False
    map_geometry: str = ""
    map_rotation: str = "auto"     # "auto" (0° or 90°, whichever is bigger) or "0" / "90" / "180" / "270"
    map_fullscreen: bool = False
    map_monitor: str = ""          # Windows device name, e.g. \\.\DISPLAY2; empty = where the window is
    map_fog: bool = True           # the game's clouds over the hidden tiles
    map_tokens_3d: bool = True     # show the game's tokens on the animated journey map
    map_backdrop: bool = True      # the game's leather + Middle-earth background instead of plain dark
    map_battle_3d: bool = False    # battle map: the 3D boards and terrain seen from above instead of the 2D tokens
    map_zoom: float = 1.0          # zoom on top of the fit, both maps (mouse wheel in the map windows)
    map_tilt: float = 35.0         # Godot 3D view, battle: camera tilt from straight down, degrees
    map_spin: float = 0.0          # Godot 3D view, battle: camera turn around the boards, degrees
    dev_mode: bool = False         # developer views, e.g. outlines of the still hidden tiles on the map
    types: dict = field(default_factory=dict)  # voice type -> {"voice": str, "effect": str|None}
    tts_backend: str = "xtts"      # tts_backends.BACKENDS key
    # backend -> its own fields (model, voices, models_dir) and "consent": bool; the address, key and region of a
    # service are the launcher's (service_store), so older files that still hold them lose them at the next save
    tts: dict = field(default_factory=dict)
    voice_profiles: dict = field(default_factory=dict)  # backend -> the voice choices kept while another is active

    _lock = threading.Lock()

    def switch_backend(self, name):
        """Keeps the voice choices of the old backend and brings back those of the new one (voice names differ)."""
        if name == self.tts_backend:
            return
        self.voice_profiles[self.tts_backend] = {"narrator_voice": self.narrator_voice,
                                                 "speech_voice": self.speech_voice, "types": dict(self.types)}
        default = {"narrator_voice": "narrator", "speech_voice": "narrator_1"} if name == "xtts" else {}
        profile = self.voice_profiles.get(name) or default
        self.narrator_voice = profile.get("narrator_voice", "")
        self.speech_voice = profile.get("speech_voice", "")
        self.types = dict(profile.get("types") or {})
        self.tts_backend = name

    @classmethod
    def load(cls, path=SETTINGS_FILE):
        s = cls()
        if Path(path).is_file():
            data = json.loads(Path(path).read_text(encoding="utf-8"))
            for k, v in data.items():
                if hasattr(s, k) and not k.startswith("_"):
                    setattr(s, k, v)
        if s.map_quality_3d not in ("fast", "balanced", "high"):
            s.map_quality_3d = "balanced"
        s.tts = {name: {k: v for k, v in cfg.items() if k not in SHARED}
                 for name, cfg in s.tts.items() if isinstance(cfg, dict)} if isinstance(s.tts, dict) else {}
        return s

    def save(self, path=SETTINGS_FILE):
        with self._lock:
            data = {k: v for k, v in asdict(self).items() if k != "paused"}
            tmp = Path(path).with_suffix(".tmp")
            tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
            tmp.replace(path)
