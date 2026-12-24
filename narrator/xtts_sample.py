"""Renders the voice-sample texts through the XTTS server for comparison with Piper."""

import argparse
import json
import time
import urllib.request
from pathlib import Path

import service_store
from voice_sample import OUT_DIR, SAMPLES, speakable


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default=service_store.value("xtts", "url", "http://127.0.0.1:8020"))
    ap.add_argument("--voice", default="narrator")
    ap.add_argument("--speed", type=float, default=1.0)
    ap.add_argument("--temperature", type=float, default=0.65)
    args = ap.parse_args()
    # the launcher's key is for the launcher's address only, never for one typed on the command line
    key = service_store.value("xtts", "key") if args.url == service_store.value("xtts", "url") else ""

    OUT_DIR.mkdir(exist_ok=True)
    text = "\n".join(speakable(s) for s in SAMPLES)
    body = json.dumps({"text": text, "voice": args.voice, "speed": args.speed,
                       "temperature": args.temperature}).encode("utf-8")
    req = urllib.request.Request(args.url.rstrip("/") + "/tts", data=body, method="POST",
                                 headers={"Content-Type": "application/json"})
    if key:
        req.add_header("Authorization", f"Bearer {key}")
    started = time.time()
    with urllib.request.urlopen(req, timeout=600) as resp:
        audio = resp.read()
        cache = resp.headers.get("X-Cache")
    out = Path(OUT_DIR) / f"xtts_{args.voice}_{args.speed}_{args.temperature}.wav"
    out.write_bytes(audio)
    print(f"kesz: {out} ({time.time() - started:.1f} s, cache: {cache})")


if __name__ == "__main__":
    main()
