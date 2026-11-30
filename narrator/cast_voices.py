"""Picks reference clips for the character voice types from Google FLEURS hu_hu (CC BY 4.0).

    python cast_voices.py [--analyze-only]

Writes tts-server/voices/<type>/ref.wav and samples/hangok/<type>.wav.
"""

import argparse
import csv
import json
import re
import sys
import tarfile
from pathlib import Path

import numpy as np

from pick_voice_sample import estimate_pitch, frame_rms, read_wav, write_wav

ROOT = Path(__file__).resolve().parent.parent
FLEURS = ROOT / "downloads" / "fleurs"
VOICES = ROOT / "tts-server" / "voices"
OUT = ROOT / "samples" / "hangok"
CACHE = FLEURS / "analysis.json"
SPLITS = ["train", "dev"]
MIN_S, MAX_S = 12, 32
ALREADY_USED = {"2933528010636502414.wav", "16463557293926838859.wav", "115787556492880564.wav"}


def pitch_track(sr, pcm):
    """Median pitch of every 0.5 s chunk (estimate_pitch works on 40 ms windows inside the chunk)."""
    win = int(sr * 0.5)
    out = []
    for i in range(0, len(pcm) - win, win):
        p = estimate_pitch(sr, pcm[i:i + win])
        if p:
            out.append(p)
    return out


def analyze_clip(sr, pcm, text):
    peak = np.abs(pcm).max()
    if peak > 0:
        pcm = pcm * (0.5 / peak)
    rms, n = frame_rms(pcm, sr)
    db = 20 * np.log10(rms)
    noise, speech = np.percentile(db, 10), np.percentile(db, 90)
    voiced = db > noise + 12
    idx = np.flatnonzero(voiced)
    if not len(idx):
        return None
    start, end = idx[0] * n, (idx[-1] + 1) * n
    track = pitch_track(sr, pcm[start:end])
    if len(track) < 8:
        return None
    letters = len(re.findall(r"\w", text))
    return {
        "snr": float(speech - noise),
        "pitch": float(np.median(track)),
        "pitch_var": float(np.std(np.log(track))),
        "rate": letters / (voiced.sum() * n / sr),
        "clip": float((np.abs(pcm) > 0.499).mean()),
        "start": int(start), "end": int(end), "dur": float((end - start) / sr),
    }


def analyze_all():
    if CACHE.is_file():
        return json.loads(CACHE.read_text(encoding="utf-8"))
    result = {}
    for split in SPLITS:
        rows = {r[1]: r for r in csv.reader(open(FLEURS / f"{split}.tsv", encoding="utf-8"), delimiter="\t")}
        wanted = {name: r for name, r in rows.items() if MIN_S * 16000 <= int(r[-2]) <= MAX_S * 16000}
        print(f"{split}: {len(wanted)} jelolt")
        with tarfile.open(FLEURS / f"{split}.tar.gz") as tar:
            for member in tar:
                name = Path(member.name).name
                if name not in wanted or name in ALREADY_USED:
                    continue
                sr, pcm = read_wav(tar.extractfile(member).read())
                a = analyze_clip(sr, pcm, wanted[name][3])
                if a:
                    a.update(split=split, gender=wanted[name][-1], text=wanted[name][2])
                    result[name] = a
    CACHE.write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")
    return result


def pick(clips):
    good = {k: v for k, v in clips.items() if v["snr"] >= 30 and v["clip"] < 0.001 and v["dur"] >= 11}
    male = {k: v for k, v in good.items() if v["gender"] == "MALE" and 70 <= v["pitch"] <= 175}
    female = {k: v for k, v in good.items() if v["gender"] == "FEMALE" and 150 <= v["pitch"] <= 300}
    m_rate = np.median([v["rate"] for v in male.values()])
    f_rate = np.median([v["rate"] for v in female.values()])
    m_pitch = np.median([v["pitch"] for v in male.values()])
    f_pitch = np.median([v["pitch"] for v in female.values()])

    # (type, pool, score: higher is better)
    rules = [
        ("torp", male, lambda v: -v["pitch"] + v["snr"] * 0.3),
        ("idos_ferfi", male, lambda v: -v["pitch"] * 0.6 - v["rate"] * 4 + v["snr"] * 0.2),
        ("ferfi", male, lambda v: -abs(v["pitch"] - m_pitch) * 2 - abs(v["rate"] - m_rate) * 3 + v["snr"] * 0.5),
        ("gonosz", male, lambda v: -abs(v["pitch"] - (m_pitch - 8)) - v["rate"] * 3 - v["pitch_var"] * 60),
        ("tunde_ferfi", male, lambda v: v["pitch"] * 0.5 - v["rate"] * 4 + v["snr"] * 0.6),
        ("hobbit", male, lambda v: v["pitch"] * 1.2 + v["rate"] * 3),
        ("ork", male, lambda v: -v["pitch"] * 0.7 + v["rate"] * 4),
        ("no", female, lambda v: -abs(v["pitch"] - f_pitch) * 2 - abs(v["rate"] - f_rate) * 3 + v["snr"] * 0.5),
        ("tunde_no", female, lambda v: v["pitch"] * 0.3 - v["rate"] * 5 + v["snr"] * 0.7 + v["pitch_var"] * 40),
        ("lany", female, lambda v: v["pitch"] * 1.2 + v["rate"] * 2),
    ]
    chosen, used = {}, set()
    for vtype, pool, score in rules:
        taken = [clips[n]["pitch"] for n in used if clips[n]["gender"] == next(iter(pool.values()))["gender"]]
        for name, v in sorted(pool.items(), key=lambda kv: -score(kv[1])):
            if name in used or any(abs(v["pitch"] - p) < 4 for p in taken):
                continue
            chosen[vtype] = name
            used.add(name)
            break
    return chosen, (m_pitch, m_rate, f_pitch, f_rate, len(male), len(female))


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--analyze-only", action="store_true")
    args = ap.parse_args()

    clips = analyze_all()
    chosen, stats = pick(clips)
    print("ferfi median: {:.0f} Hz, {:.1f} betu/s | noi median: {:.0f} Hz, {:.1f} betu/s | jo ferfi: {}, jo noi: {}".format(*stats))
    print(f"{'tipus':12} {'Hz':>5} {'tempo':>6} {'SNR':>5} {'mp':>5}  fajl / szoveg")
    for vtype, name in chosen.items():
        v = clips[name]
        print(f"{vtype:12} {v['pitch']:5.0f} {v['rate']:6.1f} {v['snr']:5.1f} {v['dur']:5.1f}  {name} / {v['text'][:60]}")
    if args.analyze_only:
        return

    OUT.mkdir(parents=True, exist_ok=True)
    tars = {s: tarfile.open(FLEURS / f"{s}.tar.gz") for s in SPLITS}
    need = {name: vtype for vtype, name in chosen.items()}
    for split, tar in tars.items():
        for member in tar:
            name = Path(member.name).name
            if name not in need or clips[name]["split"] != split:
                continue
            sr, pcm = read_wav(tar.extractfile(member).read())
            v = clips[name]
            clip = pcm[max(0, v["start"] - sr // 10): v["end"] + sr // 5]
            clip = clip * (0.9 / max(1e-6, np.abs(clip).max()))
            folder = VOICES / need[name]
            folder.mkdir(parents=True, exist_ok=True)
            write_wav(folder / "ref.wav", sr, clip)
            write_wav(OUT / f"{need[name]}.wav", sr, clip)
    with open(VOICES / "FORRAS.txt", "a", encoding="utf-8") as fh:
        fh.write("\nSzereplohangok: Google FLEURS (hu_hu), CC BY 4.0\n")
        for vtype, name in chosen.items():
            fh.write(f"{vtype}: {clips[name]['split']}/{name}\n")
    print(f"mentve: {VOICES}\\<tipus>\\ref.wav es {OUT}")


if __name__ == "__main__":
    main()
