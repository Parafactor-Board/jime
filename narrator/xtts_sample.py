"""Renders the voice-sample texts through the XTTS server for comparison with Piper."""

import argparse
import json
import os
import time
import urllib.request
from pathlib import Path

from voice_sample import OUT_DIR, SAMPLES, speakable


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default=os.environ.get("TTS_URL", "http://10.20.10.105:8020"))
    ap.add_argument("--voice", default="narrator")
    ap.add_argument("--key", default=os.environ.get("TTS_API_KEY", ""))
    ap.add_argument("--speed", type=float, default=1.0)
    ap.add_argument("--temperature", type=float, default=0.65)
    args = ap.parse_args()

    OUT_DIR.mkdir(exist_ok=True)
    text = "\n".join(speakable(s) for s in SAMPLES)
    body = json.dumps({"text": text, "voice": args.voice, "speed": args.speed,
                       "temperature": args.temperature}).encode("utf-8")
    req = urllib.request.Request(args.url.rstrip("/") + "/tts", data=body, method="POST",
                                 headers={"Content-Type": "application/json"})
    if args.key:
        req.add_header("Authorization", f"Bearer {args.key}")
    started = time.time()
    with urllib.request.urlopen(req, timeout=600) as resp:
        audio = resp.read()
        cache = resp.headers.get("X-Cache")
    out = Path(OUT_DIR) / f"xtts_{args.voice}_{args.speed}_{args.temperature}.wav"
    out.write_bytes(audio)
    print(f"kesz: {out} ({time.time() - started:.1f} s, cache: {cache})")


if __name__ == "__main__":
    main()
