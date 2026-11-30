"""Queries the dumped Hungarian localization CSVs (downloads/texts/hu/*.txt).

    python tools/loc_query.py glyphs
    python tools/loc_query.py key <regex>
    python tools/loc_query.py text <regex> [--limit N]
"""

import csv
import re
import sys
from pathlib import Path

LOC_DIR = Path(__file__).resolve().parent.parent / "downloads" / "texts" / "hu"


def load():
    rows = {}
    for f in sorted(LOC_DIR.glob("*.txt")):
        for r in csv.reader(open(f, encoding="utf-8")):
            if len(r) >= 2 and r[0] and not r[0].startswith("//"):
                rows.setdefault(r[0], (f.stem, r[1]))
    return rows


def show(text):
    return "".join(f"<U+{ord(c):04X}>" if 0xE000 <= ord(c) <= 0xF8FF else c for c in text)


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    cmd, pattern = sys.argv[1], (sys.argv[2] if len(sys.argv) > 2 else "")
    limit = int(sys.argv[sys.argv.index("--limit") + 1]) if "--limit" in sys.argv else 40
    rows = load()
    if cmd == "glyphs":
        for k, (_, v) in rows.items():
            if k.startswith("GLYPH_"):
                print(k, show(v))
        return
    rx = re.compile(pattern)
    n = 0
    for k, (src, v) in rows.items():
        if (cmd == "key" and rx.search(k)) or (cmd == "text" and rx.search(v)):
            print(f"{src}:{k} = {show(v)}")
            n += 1
            if n >= limit:
                break


if __name__ == "__main__":
    main()
