"""Decides who speaks a speech segment and which voice type / effect should voice it."""

import io
import re
import subprocess
import time
import wave
from functools import lru_cache

OUTPUT_SR = 24000

# voice type -> (XTTS voice, ffmpeg effect key or None, temperature)
VOICE_TYPES = {
    "mesélő": ("narrator", None, 0.65),
    "ferfi": ("narrator_1", None, 0.75),
    "idos_ferfi": ("idos_ferfi", None, 0.7),
    "torp": ("torp", "torp", 0.75),
    "torp_szellem": ("torp", "szellem", 0.7),
    "tunde_ferfi": ("tunde_ferfi", "tunde", 0.65),
    "tunde_no": ("tunde_no", "tunde", 0.65),
    "hobbit": ("hobbit", None, 0.8),
    "ork": ("ork", "ork", 0.8),
    "gonosz": ("gonosz", None, 0.7),
    "szellem": ("narrator_2", "szellem", 0.7),
    "fenevad": ("ork", "fenevad", 0.8),
    "no": ("no", None, 0.75),
    "lany": ("lany", "lany", 0.8),
}

# ffmpeg filter chains on the 24 kHz XTTS output
EFFECTS = {
    "torp": "asetrate=24000*0.94,aresample=24000,atempo=1.064",
    "tunde": "aecho=0.8:0.7:45:0.18",
    "ork": "asetrate=24000*0.86,aresample=24000,atempo=1.163,acrusher=bits=12:mix=0.12,volume=1.2,alimiter",
    "szellem": "asetrate=24000*0.93,aresample=24000,atempo=1.075,highpass=f=150,aecho=0.8:0.85:70|140:0.35|0.22",
    "fenevad": "asetrate=24000*0.74,aresample=24000,atempo=1.35,aecho=0.6:0.5:25:0.25,volume=1.3,alimiter",
    "lany": "asetrate=24000*1.06,aresample=24000,atempo=0.943",
}

NAMES = {
    "torp": ["Onar", "Buri", "Tolorin", "Khuzdul"],
    "torp_szellem": ["Eitri"],
    "tunde_ferfi": ["Galatir", "Thranduil", "Glorfindel", "Triwath", "Ieon"],
    "tunde_no": ["Merenil"],
    "no": ["Eadris", "Ursa", "Mari", "Saerid", "Hirtha", "Hanna", "Indra", "Yenna", "Nalka"],
    "idos_ferfi": ["Théoden", "Denethor", "Bain", "Brelegond"],
    "gonosz": ["Grima", "Gríma", "Angon", "Atarin", "Szarumán"],
    "ork": ["Gulgotar", "Golgoz"],
    "szellem": ["Sarj", "Féregboszorkány"],
    "fenevad": ["Feketeagyar"],
    "hobbit": ["Meldrum", "Cottor", "Zsizsik", "Ollie"],
    "ferfi": ["Varick", "Halbarad", "Alatrenar", "Olavi", "Lorcán", "Asgrim", "Evensong", "Dugan", "Elena"],
}
ROLES = {
    "torp": ["törp"],
    "tunde_ferfi": ["tünde"],
    "no": ["nő", "asszony", "úrnő", "királynő", "boszorkány", "anya"],
    "lany": ["lány", "kislány", "gyerek", "gyermek", "fiú", "kisfiú"],
    "idos_ferfi": ["öregember", "öreg", "király", "vénember", "agg"],
    "hobbit": ["hobbit"],
    "ork": ["ork", "kobold", "uruk"],
    "szellem": ["szellem", "lidérc", "kísértet", "élőholt", "csontváz", "árny", "hang"],
    "fenevad": ["varg", "farkas", "troll", "pók", "szörnyeteg", "fenevad", "sárkány"],
    "ferfi": ["férfi", "farmer", "őr", "katona", "kapitány", "kereskedő", "utazó", "szónok", "kocsmáros",
              "lovag", "vadász", "kósza", "harcos", "parancsnok", "elöljáró", "ember"],
}
SPEECH_VERBS = re.compile(
    r"^\S*\s*(mondja|mondta|szól|szólal|kiált|kérd|felel|válaszol|sziszeg|suttog|mormol|morog|nevet|sóhajt|motyog|"
    r"üvölt|ordít|hörög|dörmög|folytat|teszi hozzá|hozzáteszi|kezdi|mordul|szólít|vág|vet|jelent|kérlel|nyög|hadar|zeng)"
)
FEMALE_TYPES = {"no", "tunde_no", "lany"}
FEMALE_ROLES = {"nő", "asszony", "úrnő", "királynő", "boszorkány", "anya", "lány", "kislány"}
GENERIC_ROLES = FEMALE_ROLES | {"férfi", "ember", "tünde", "öreg", "öregember", "fiú"}
_NAME_INDEX = {name: t for t, names in NAMES.items() for name in names}
_ROLE_INDEX = {role: t for t, roles in ROLES.items() for role in roles}
CARRY_S = 60


def _find_type(text, max_words):
    """Speaker = the subject, which in these texts stands within the first few words of the sentence."""
    words = re.findall(r"[\wáéíóöőúüűÁÉÍÓÖŐÚÜŰ]+", text)[:max_words]
    for word in words:
        if word[:1].isupper():
            for name, vtype in _NAME_INDEX.items():
                if word.startswith(name) and len(word) - len(name) <= 5:
                    return name, vtype
    for word in words:
        if word.lower() in _ROLE_INDEX:
            return word.lower(), _ROLE_INDEX[word.lower()]
    return None


def _mentioned_names(text):
    """Names that open a sentence (the subject), e.g. 'Merenillel találkozol', 'Halbarad bólint'."""
    found = []
    for sentence in re.split(r"(?<=[.!?…])\s+", text):
        for word in re.findall(r"[\wáéíóöőúüűÁÉÍÓÖŐÚÜŰ]+", sentence)[:2]:
            match = next(((n, t) for n, t in _NAME_INDEX.items()
                          if word[:1].isupper() and word.startswith(n) and len(word) - len(n) <= 5), None)
            if match:
                found.append(match)
                break
    return found


def _resolve_role(found, mentioned):
    """'a lány füttyent' after 'Merenillel találkozol' -> Merenil, if the gender fits."""
    role, _ = found
    if role not in GENERIC_ROLES:
        return found
    female = role in FEMALE_ROLES
    for name, vtype in reversed(mentioned):
        if (vtype in FEMALE_TYPES) == female:
            return name, vtype
    return found


def _last_sentence(text):
    parts = [p for p in re.split(r"(?<=[.!?…])\s+", text) if p.strip()]
    return parts[-1] if parts else ""


class Casting:
    """Assigns a speaker to every speech segment; remembers the last speaker across popups for a while."""

    def __init__(self, default_type="ferfi"):
        self.default_type = default_type
        self.last = None  # (speaker, vtype, time)

    def assign(self, segments, now=None):
        """Returns [(segment, speaker, vtype)] with vtype "mesélő" for non-speech segments."""
        now = time.monotonic() if now is None else now
        carried = self.last if self.last and now - self.last[2] < CARRY_S else None
        current = carried[:2] if carried else None
        mentioned = []
        out = []
        for i, seg in enumerate(segments):
            if seg.kind != "speech":
                mentioned += _mentioned_names(seg.text)
                out.append((seg, None, "mesélő"))
                continue
            after = segments[i + 1].text if i + 1 < len(segments) and segments[i + 1].kind == "narration" else ""
            before = segments[i - 1].text if i > 0 and segments[i - 1].kind == "narration" else ""
            found = None
            if after and (after[:1].islower() or SPEECH_VERBS.match(after)):
                found = _find_type(after, 6)
            if not found and before:
                found = _find_type(_last_sentence(before), 4)
            if found:
                current = _resolve_role(found, mentioned)
            speaker, vtype = current if current else ("?", self.default_type)
            out.append((seg, speaker, vtype))
        if current:
            self.last = (current[0], current[1], now)
        return out


@lru_cache(maxsize=1)
def _ffmpeg():
    import imageio_ffmpeg
    return imageio_ffmpeg.get_ffmpeg_exe()


def apply_effect(wav_bytes, effect):
    if not effect:
        return wav_bytes
    chain = f"aresample={OUTPUT_SR}," + EFFECTS[effect]   # the chains assume 24 kHz; Piper gives 22.05 kHz
    proc = subprocess.run(
        [_ffmpeg(), "-hide_banner", "-loglevel", "error", "-f", "wav", "-i", "pipe:0",
         "-af", chain, "-ar", str(OUTPUT_SR), "-ac", "1", "-f", "s16le", "pipe:1"],
        input=wav_bytes, capture_output=True, timeout=30, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    if proc.returncode != 0 or not proc.stdout:
        return wav_bytes
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(OUTPUT_SR)
        wf.writeframes(proc.stdout)
    return buf.getvalue()
