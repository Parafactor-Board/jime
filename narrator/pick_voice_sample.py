"""Picks clean male reference clips from Google FLEURS (CC BY 4.0) for XTTS voice cloning."""

import csv
import io
import shutil
import tarfile
import wave
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
FLEURS = ROOT / "downloads" / "fleurs"
VOICES = ROOT / "tts-server" / "voices"
SAMPLES = ROOT / "samples"
CANDIDATES = 6
KEEP = 3


def read_wav(data):
    """Reads PCM16 or IEEE-float RIFF/WAVE data (FLEURS ships float32)."""
    pos, fmt, raw = 12, None, None
    while pos + 8 <= len(data):
        cid, size = data[pos:pos + 4], int.from_bytes(data[pos + 4:pos + 8], "little")
        body = data[pos + 8:pos + 8 + size]
        if cid == b"fmt ":
            fmt = (int.from_bytes(body[0:2], "little"), int.from_bytes(body[2:4], "little"),
                   int.from_bytes(body[4:8], "little"), int.from_bytes(body[14:16], "little"))
        elif cid == b"data":
            raw = body
        pos += 8 + size + (size & 1)
    tag, channels, sr, bits = fmt
    if tag == 3 and bits == 32:
        pcm = np.frombuffer(raw, dtype="<f4").astype(np.float32)
    elif tag == 1 and bits == 16:
        pcm = np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768
    else:
        raise ValueError(f"nem tamogatott wav formatum: tag={tag} bits={bits}")
    if channels > 1:
        pcm = pcm.reshape(-1, channels).mean(axis=1)
    return sr, pcm


def write_wav(path, sr, pcm):
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes((np.clip(pcm, -1, 1) * 32767).astype(np.int16).tobytes())


def frame_rms(pcm, sr, ms=30):
    n = int(sr * ms / 1000)
    frames = pcm[: len(pcm) // n * n].reshape(-1, n)
    return np.sqrt((frames ** 2).mean(axis=1) + 1e-12), n


def analyze(sr, pcm):
    rms, n = frame_rms(pcm, sr)
    db = 20 * np.log10(rms)
    noise = np.percentile(db, 10)
    speech = np.percentile(db, 90)
    voiced = db > noise + 12
    idx = np.flatnonzero(voiced)
    start, end = (idx[0] * n, (idx[-1] + 1) * n) if len(idx) else (0, len(pcm))
    pitch = estimate_pitch(sr, pcm[start:end])
    return {"snr_db": speech - noise, "speech_ratio": voiced.mean(), "start": start, "end": end, "pitch_hz": pitch}


def estimate_pitch(sr, pcm):
    win = int(sr * 0.04)
    pitches = []
    for i in range(0, len(pcm) - win, win):
        seg = pcm[i:i + win] - pcm[i:i + win].mean()
        if np.sqrt((seg ** 2).mean()) < 0.02:
            continue
        ac = np.correlate(seg, seg, "full")[win - 1:]
        lo, hi = int(sr / 300), int(sr / 70)
        lag = lo + int(np.argmax(ac[lo:hi]))
        if ac[lag] > 0.3 * ac[0]:
            pitches.append(sr / lag)
    return float(np.median(pitches)) if pitches else 0.0


def main():
    rows = list(csv.reader(open(FLEURS / "dev.tsv", encoding="utf-8"), delimiter="\t"))
    rows = [r for r in rows if r[-1].upper() == "MALE" and 12 * 16000 <= int(r[-2]) <= 32 * 16000]
    rows.sort(key=lambda r: -int(r[-2]))
    wanted = {r[1]: r for r in rows[:CANDIDATES * 3]}

    clips = {}
    with tarfile.open(FLEURS / "dev.tar.gz") as tar:
        for member in tar:
            name = Path(member.name).name
            if name in wanted:
                clips[name] = tar.extractfile(member).read()

    scored = []
    for name, data in clips.items():
        sr, pcm = read_wav(data)
        a = analyze(sr, pcm)
        scored.append((a["snr_db"], name, sr, pcm, a))
    scored.sort(key=lambda s: -s[0])

    print(f"{'SNR':>6} {'beszed%':>8} {'hz':>6} {'mp':>5}  fajl / szoveg")
    for snr, name, sr, pcm, a in scored[:CANDIDATES]:
        print(f"{snr:6.1f} {a['speech_ratio'] * 100:7.0f}% {a['pitch_hz']:6.0f} "
              f"{(a['end'] - a['start']) / sr:5.1f}  {name} / {wanted[name][2][:70]}")

    male = [s for s in scored if 70 <= s[4]["pitch_hz"] <= 165][:KEEP]
    SAMPLES.mkdir(exist_ok=True)
    for old in VOICES.glob("narrator*"):
        if old.is_dir():
            shutil.rmtree(old)
        else:
            old.unlink()
    for i, (snr, name, sr, pcm, a) in enumerate(male, start=1):
        clip = pcm[max(0, a["start"] - sr // 10): a["end"] + sr // 5]
        clip = clip * (0.9 / max(1e-6, np.abs(clip).max()))
        folder = VOICES / f"narrator_{i}"
        folder.mkdir(parents=True, exist_ok=True)
        write_wav(folder / "ref.wav", sr, clip)
        write_wav(SAMPLES / f"fleurs_jelolt_{i}.wav", sr, clip)
        print(f"narrator_{i}: {name} (SNR {snr:.1f} dB, {a['pitch_hz']:.0f} Hz)")
    if male:
        shutil.copytree(VOICES / "narrator_1", VOICES / "narrator")
        print("alapertelmezett hang: narrator = narrator_1")
    (VOICES / "FORRAS.txt").write_text(
        "A narrator* hangmintak forrasa: Google FLEURS (hu_hu, dev), CC BY 4.0\n"
        "https://huggingface.co/datasets/google/fleurs\n"
        + "".join(f"narrator_{i}: {s[1]}\n" for i, s in enumerate(male, start=1)),
        encoding="utf-8")


if __name__ == "__main__":
    main()
