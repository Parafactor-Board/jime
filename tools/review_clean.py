"""Runs narrator/text_clean over the whole Hungarian localization and reports suspicious results.

    python tools/review_clean.py [--samples N] [--out downloads/clean_review.txt]
"""

import argparse
import random
import re
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "narrator"))

from loc_query import load  # noqa: E402
from text_clean import message_segments  # noqa: E402

CHECKS = {
    "glyph_left": lambda s: re.search(r"[\ue000-\uf8ff]", s.text),
    "tag_left": lambda s: re.search(r"\[/?[a-zA-Z0-9]{1,8}\]?", s.text),
    "dash_left": lambda s: re.search(r"(^|\s)[-–—](\s|$)", s.text),
    "speech_lower": lambda s: s.kind == "speech" and s.text[:1].islower(),
    "speech_tiny": lambda s: s.kind == "speech" and len(s.text) < 4,
    "long_narr_after_speech": None,
}


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--samples", type=int, default=25)
    ap.add_argument("--out", default=str(ROOT / "downloads" / "clean_review.txt"))
    args = ap.parse_args()

    rows = load()
    issues, examples, kinds = Counter(), {}, Counter()
    dialogue = []
    for key, (src, raw) in rows.items():
        if key.startswith(("UI_", "GLYPH_")) or not raw.strip():
            continue
        segs = message_segments(raw)
        kinds.update(s.kind for s in segs)
        if any(s.kind == "speech" for s in segs):
            dialogue.append((src, key, raw, segs))
        for s in segs:
            for name, check in CHECKS.items():
                if check and check(s):
                    issues[name] += 1
                    examples.setdefault(name, []).append((src, key, s))

    print(f"szovegek: {len(rows)}, parbeszedes: {len(dialogue)}, szegmensek: {dict(kinds)}")
    for name, n in issues.most_common():
        print(f"  {name}: {n}")
        for src, key, s in examples[name][:3]:
            print(f"      {src}:{key} [{s.kind}] {s.text[:140]}")

    random.seed(7)
    with open(args.out, "w", encoding="utf-8") as fh:
        for src, key, raw, segs in random.sample(dialogue, min(args.samples, len(dialogue))):
            fh.write(f"=== {src}:{key}\nEREDETI: {raw}\n")
            for s in segs:
                fh.write(f"  [{s.kind[:5]}] {s.text}\n")
            fh.write("\n")
    print(f"minta: {args.out}")


if __name__ == "__main__":
    main()
