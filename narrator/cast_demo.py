"""Renders one real line per character voice type (found in the localization) into samples/szereplok.wav.

    python cast_demo.py [--types torp,ork,...]
"""

import argparse
import io
import os
import sys
import wave
from pathlib import Path

import numpy as np

from casting import VOICE_TYPES, Casting, apply_effect
from jime_narrator import TtsClient
from settings import Settings
from text_clean import message_segments

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
from loc_query import load  # noqa: E402

TITLES = {
    "ferfi": "Férfi", "idos_ferfi": "Idős férfi, király", "torp": "Törp", "torp_szellem": "Törpszellem",
    "tunde_ferfi": "Tünde férfi", "tunde_no": "Tünde nő", "hobbit": "Hobbit", "ork": "Ork",
    "gonosz": "Alattomos gonosz", "szellem": "Szellem", "fenevad": "Fenevad", "no": "Nő", "lany": "Lány",
}


def find_lines(rows, types):
    lines = {}
    for key, (src, raw) in rows.items():
        if key.startswith(("UI_", "GLYPH_")):
            continue
        for seg, speaker, vtype in Casting().assign(message_segments(raw), now=0):
            if seg.kind == "speech" and vtype in types and vtype not in lines and speaker != "?" \
                    and 50 <= len(seg.text) <= 170:
                lines[vtype] = (speaker, seg.text, f"{src}:{key}")
    return lines


def pcm_of(wav):
    with wave.open(io.BytesIO(wav)) as wf:
        return wf.getframerate(), np.frombuffer(wf.readframes(wf.getnframes()), dtype=np.int16)


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default=os.environ.get("TTS_URL", "http://10.20.10.105:8020"))
    ap.add_argument("--key", default=os.environ.get("TTS_API_KEY", ""))
    ap.add_argument("--types", default=",".join(t for t in VOICE_TYPES if t != "mesélő"))
    args = ap.parse_args()

    settings = Settings.load()
    settings.url, settings.key = args.url, args.key or settings.key
    tts = TtsClient(settings)
    available = set(tts.voices())
    types = [t for t in args.types.split(",") if t in VOICE_TYPES]
    lines = find_lines(load(), set(types))
    pieces, sr = [], 24000
    for vtype in types:
        if vtype not in lines:
            print(f"{vtype}: nincs talalt mondat")
            continue
        voice, effect, temperature = VOICE_TYPES[vtype]
        if voice not in available:
            print(f"{vtype}: a '{voice}' hang nincs a szerveren, kihagyom")
            continue
        speaker, text, where = lines[vtype]
        print(f"{vtype:12} [{voice}{'+' + effect if effect else ''}] {speaker}: {text}   ({where})")
        sr, intro = pcm_of(tts.fetch(f"{TITLES[vtype]}.", "narrator", 0.6))
        _, line = pcm_of(apply_effect(tts.fetch(text, voice, temperature), effect))
        pieces += [intro, np.zeros(int(sr * 0.4), dtype=np.int16), line, np.zeros(int(sr * 1.0), dtype=np.int16)]
    if not pieces:
        return
    out = ROOT / "samples" / "szereplok.wav"
    with wave.open(str(out), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(np.concatenate(pieces).tobytes())
    print(f"kesz: {out} ({sum(len(p) for p in pieces) / sr:.0f} mp)")


if __name__ == "__main__":
    main()
