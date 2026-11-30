"""Lists the real message / choice texts captured by JimeProbe or JimeBridge logs.

    python tools/probe_texts.py <log.jsonl> [--dialogue] [--seq] [--limit N]
"""

import argparse
import json
import re
import sys

PLACEHOLDER = re.compile(r"^(Message(\nMessage)*|UI_[A-Z_0-9]+)$")
DIALOGUE = re.compile(r"(^|\s)[-–—]\s|[„“”\"»«]")
INTERESTING = re.compile(r"Label_Message$|Label_Choice\d$|Label_Objective$")


def records(path):
    with open(path, encoding="utf-8", errors="replace") as fh:
        for line in fh:
            try:
                yield json.loads(line)
            except ValueError:
                continue


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("log")
    ap.add_argument("--dialogue", action="store_true", help="only texts that look like dialogue")
    ap.add_argument("--seq", action="store_true", help="chronological message/choice/answer sequence")
    ap.add_argument("--limit", type=int, default=60)
    args = ap.parse_args()

    seen, shown = set(), 0
    for r in records(args.log):
        path = r.get("path") or ""
        label = r.get("label") or path.rsplit("/", 1)[-1]
        text = r.get("text")
        kind = r.get("kind") or r.get("type")
        if args.seq and kind in ("answer",) or (args.seq and "OnChoice" in json.dumps(r)[:400]):
            print(f"{r.get('frame')}  >>> {kind} {json.dumps(r, ensure_ascii=False)[:200]}")
            continue
        if not text or not INTERESTING.search(label) or PLACEHOLDER.match(text):
            continue
        if args.dialogue and not DIALOGUE.search(text):
            continue
        if not args.seq:
            if text in seen:
                continue
            seen.add(text)
        print(f"{r.get('frame')}  [{label}] {path.split('/')[-3] if path.count('/') > 2 else ''}")
        print("    " + text.replace("\n", "\n    "))
        shown += 1
        if shown >= args.limit:
            break


if __name__ == "__main__":
    main()
