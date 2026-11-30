"""Collects proper nouns of the Hungarian localization whose spelling looks foreign (pronunciation candidates).

    python tools/foreign_words.py          # writes narrator/sablon/hu/kiejtes_jeloltek.txt ("count<TAB>stem")
"""

import collections
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "narrator"))
from loc_query import load  # noqa: E402
from pronounce import looks_foreign  # noqa: E402
from text_clean import speakable  # noqa: E402

OUT = ROOT / "narrator" / "sablon" / "hu" / "kiejtes_jeloltek.txt"
WORD_RE = re.compile(r"[A-Za-zÀ-ÿŐőŰű]+(?:-[A-Za-zÀ-ÿŐőŰű]+)*")
SENTENCE_START_RE = re.compile(r"(^|[.!?…:]\s+|[„\"(]\s*)$")
MAX_SUFFIX = 7


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    counts = collections.Counter()
    proper = set()
    lower = set()
    for _, (_, text) in load().items():
        text = speakable(text)
        for m in WORD_RE.finditer(text):
            word = m.group(0)
            if word[:1].islower():
                lower.add(word.lower())
                continue
            counts[word] += 1
            if not SENTENCE_START_RE.search(text[:m.start()]):
                proper.add(word)
    words = [w for w in counts if w in proper and w.lower() not in lower and looks_foreign(w)]
    stems = collections.Counter()
    for word in sorted(words, key=len):
        stem = next((s for s in stems if word.startswith(s) and len(s) >= 4
                     and (len(word) - len(s) <= MAX_SUFFIX) and word[len(s):].replace("-", "").islower()), None)
        stems[stem or word] += counts[word]
    with open(OUT, "w", encoding="utf-8") as fh:
        for stem, n in sorted(stems.items(), key=lambda x: (-x[1], x[0])):
            fh.write(f"{n}\t{stem}\n")
    print(f"{len(stems)} jelolt -> {OUT}")


if __name__ == "__main__":
    main()
