"""Renders a few dialogue-heavy localization texts segment by segment through the XTTS server.

    python dialogue_demo.py [--speech-voice narrator_1] [--keys KEY1,KEY2]
"""

import argparse
import io
import json
import sys
import urllib.request
import wave
from pathlib import Path

import numpy as np

import service_store
from text_clean import message_segments

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
from loc_query import load  # noqa: E402

DEFAULT_KEYS = "C_FARMER_CHOICE,A10_ORATOR_REPLY_3_1,TALES_OF_GLORY_HOBBIT_REWARD"
GAP_S = {"same": 0.25, "change": 0.45}


def tts(url, key, text, voice, temperature):
    body = json.dumps({"text": text, "voice": voice, "temperature": temperature}).encode()
    req = urllib.request.Request(url.rstrip("/") + "/tts", data=body, method="POST",
                                 headers={"Content-Type": "application/json"})
    if key:
        req.add_header("Authorization", f"Bearer {key}")
    with urllib.request.urlopen(req, timeout=600) as resp:
        with wave.open(io.BytesIO(resp.read())) as wf:
            sr = wf.getframerate()
            pcm = np.frombuffer(wf.readframes(wf.getnframes()), dtype=np.int16)
    return sr, pcm


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default=service_store.value("xtts", "url", "http://127.0.0.1:8020"))
    ap.add_argument("--voice", default="narrator")
    ap.add_argument("--speech-voice", default="", help="separate voice for character speech")
    ap.add_argument("--keys", default=DEFAULT_KEYS)
    args = ap.parse_args()

    # the launcher's key is for the launcher's address only, never for one typed on the command line
    key = service_store.value("xtts", "key") if args.url == service_store.value("xtts", "url") else ""
    rows = load()
    pieces, sr, prev_kind = [], 24000, None
    for loc_key in args.keys.split(","):
        for seg in message_segments(rows[loc_key][1]):
            voice = args.speech_voice if seg.kind == "speech" and args.speech_voice else args.voice
            temperature = 0.75 if seg.kind == "speech" else 0.65
            print(f"[{seg.kind[:5]}:{voice}] {seg.text}")
            sr, pcm = tts(args.url, key, seg.text, voice, temperature)
            if pieces:
                gap = GAP_S["same" if seg.kind == prev_kind else "change"]
                pieces.append(np.zeros(int(sr * gap), dtype=np.int16))
            pieces.append(pcm)
            prev_kind = seg.kind
        pieces.append(np.zeros(sr, dtype=np.int16))

    suffix = f"_{args.speech_voice}" if args.speech_voice else ""
    out = ROOT / "samples" / f"parbeszed_{args.voice}{suffix}.wav"
    with wave.open(str(out), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(np.concatenate(pieces).tobytes())
    print(f"kesz: {out} ({sum(len(p) for p in pieces) / sr:.1f} mp)")


if __name__ == "__main__":
    main()
