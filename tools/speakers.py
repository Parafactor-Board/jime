"""Estimates who speaks in the Hungarian localization: names / roles next to speech segments.

    python tools/speakers.py [--top 80]
"""

import argparse
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "narrator"))

from loc_query import load  # noqa: E402
from text_clean import message_segments  # noqa: E402

ROLES = {
    "nő": "nő", "asszony": "nő", "lány": "nő", "anya": "nő", "úrnő": "nő", "boszorkány": "nő", "királynő": "nő",
    "férfi": "férfi", "öregember": "idős férfi", "öreg": "idős férfi", "fiú": "gyerek", "gyermek": "gyerek",
    "gyerek": "gyerek", "farmer": "férfi", "lovag": "férfi", "őr": "férfi", "katona": "férfi", "kapitány": "férfi",
    "kereskedő": "férfi", "utazó": "férfi", "szónok": "férfi", "király": "férfi", "kocsmáros": "férfi",
    "törp": "törp", "tünde": "tünde", "hobbit": "hobbit", "ork": "ork", "kobold": "ork", "troll": "troll",
    "varg": "fenevad", "farkas": "fenevad", "pók": "fenevad", "szörnyeteg": "fenevad", "sárkány": "fenevad",
    "szellem": "szellem", "lidérc": "szellem", "kísértet": "szellem", "élőholt": "szellem", "csontváz": "szellem",
    "hang": "szellem",
}
SPEECH_VERBS = r"(mondja|mondta|szól|szólal|kiált|kiáltja|kérdi|kérdezi|feleli|válaszol|sziszegi|suttogja|mormolja|morogja|" \
               r"nevet|sóhajt|motyogja|üvölti|ordítja|hörgi|dörmögi|folytatja|teszi hozzá|hozzáteszi|kezdi|mordul|szólít)"
STOP = {"A", "Az", "Egy", "Ha", "De", "És", "Ő", "Ez", "Te", "Ti", "Mi", "Ön", "Már", "Most", "Nem", "Igen", "Ó",
        "Amikor", "Miközben", "Aztán", "Azzal", "Ezzel", "Ahogy", "Mielőtt", "Hogy", "Hát", "Nos", "Talán", "Megye",
        "Középfölde", "Gondor", "Arnor", "Rohan", "Mordor", "Suhatag", "Bree", "Brí", "Dúnfölde", "Annúminas", "Umbar",
        "Eriador", "Fornost", "Erebor", "Dale", "Emberek", "Végzete", "Kószák", "Fehér", "Ezután", "Helyezz", "Kapsz"}


def name_stems(rows):
    """Capitalized tokens that appear mid-sentence often enough to be character names."""
    counts = Counter()
    for _, (_, raw) in rows.items():
        for m in re.finditer(r"(?<=[a-záéíóöőúüű,] )([A-ZÁÉÍÓÖŐÚÜŰ][a-záéíóöőúüű]{2,})", raw):
            counts[m.group(1)] += 1
    stems = {}
    for word, n in counts.most_common():
        if n < 3 or word in STOP:
            continue
        base = next((s for s in stems if word.startswith(s) and len(word) - len(s) <= 5), None)
        if base is None:
            stems[word] = word
    return set(stems)


def speaker_of(context, stems):
    names = [w for w in re.findall(r"[A-ZÁÉÍÓÖŐÚÜŰ][a-záéíóöőúüű]{2,}", context) if w not in STOP]
    for w in names:
        stem = max((s for s in stems if w.startswith(s) and len(w) - len(s) <= 5), key=len, default=None)
        if stem:
            return stem
    for word in re.findall(r"[a-záéíóöőúüű]+", context.lower()):
        if word in ROLES:
            return "(" + word + ")"
    return None


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--top", type=int, default=80)
    args = ap.parse_args()
    rows = load()
    stems = name_stems(rows)

    found = []  # (src, key, speaker or None, chars)
    for key, (src, raw) in rows.items():
        if key.startswith(("UI_", "GLYPH_")):
            continue
        segs = message_segments(raw)
        last = None
        for i, seg in enumerate(segs):
            if seg.kind != "speech":
                continue
            after = segs[i + 1].text if i + 1 < len(segs) and segs[i + 1].kind == "narration" else ""
            before = segs[i - 1].text if i > 0 and segs[i - 1].kind == "narration" else ""
            ctx = after if re.match(r"^\S*\s*" + SPEECH_VERBS, after) or (after[:1].islower()) else ""
            who = speaker_of(ctx, stems) if ctx else None
            who = who or speaker_of(before.split(".")[-2] if before.count(".") >= 1 else before, stems)
            who = who or last
            last = who or last
            found.append((src, key, who, len(seg.text)))

    def scene(key):
        parts = key.split("_")
        return "_".join(parts[:2]) if len(parts) > 2 else key

    by_scene = defaultdict(Counter)
    for src, key, who, _ in found:
        if who:
            by_scene[(src, scene(key))][who] += 1

    lines, chars, campaigns, unknown = Counter(), Counter(), defaultdict(set), 0
    total_speech_chars = 0
    for src, key, who, n in found:
        total_speech_chars += n
        if not who and by_scene[(src, scene(key))]:
            who = by_scene[(src, scene(key))].most_common(1)[0][0]
        if not who:
            unknown += 1
            who = "?"
        lines[who] += 1
        chars[who] += n
        campaigns[who].add(src.replace("_hu", ""))

    print(f"beszedreszek: {sum(lines.values())}, ebbol azonositatlan: {unknown}, beszed osszesen ~{total_speech_chars / 14 / 60:.0f} perc")
    print(f"{'szereplo':22} {'resz':>5} {'perc':>5}  kampanyok")
    for who, n in lines.most_common(args.top):
        print(f"{who:22} {n:5} {chars[who] / 14 / 60:5.1f}  {','.join(sorted(campaigns[who]))}")


if __name__ == "__main__":
    main()
