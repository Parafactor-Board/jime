"""Finds the cleanest speech window in a long recording and saves it as an XTTS reference voice.

    python cut_reference.py <input.wav> --analyze
    python cut_reference.py <input.wav> --voice narrator_bacs [--start 42.5 --length 25]
"""

import argparse
from pathlib import Path

import numpy as np

from pick_voice_sample import estimate_pitch, frame_rms, read_wav, write_wav

ROOT = Path(__file__).resolve().parent.parent
VOICES = ROOT / "tts-server" / "voices"
SAMPLES = ROOT / "samples"
TARGET_SR = 22050


def resample(pcm, sr, target):
    if sr == target:
        return pcm
    n = int(len(pcm) * target / sr)
    return np.interp(np.linspace(0, len(pcm) - 1, n), np.arange(len(pcm)), pcm).astype(np.float32)


def window_scores(pcm, sr, length):
    rms, n = frame_rms(pcm, sr)
    db = 20 * np.log10(rms)
    fps = sr / n
    win = int(length * fps)
    step = int(fps)
    out = []
    for i in range(0, len(db) - win, step):
        seg = db[i:i + win]
        if seg.min() < -100:
            continue
        floor, peak = np.percentile(seg, 10), np.percentile(seg, 90)
        speech = (seg > floor + 12).mean()
        out.append((i / fps, floor, peak - floor, speech))
    return out


def snap_to_pause(pcm, sr, t, search=1.5):
    rms, n = frame_rms(pcm, sr, ms=20)
    i0 = max(0, int((t - search) * sr / n))
    i1 = min(len(rms), int((t + search) * sr / n))
    return (i0 + int(np.argmin(rms[i0:i1]))) * n / sr


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("wav")
    ap.add_argument("--analyze", action="store_true")
    ap.add_argument("--voice")
    ap.add_argument("--start", type=float)
    ap.add_argument("--length", type=float, default=25.0)
    args = ap.parse_args()

    sr, pcm = read_wav(Path(args.wav).read_bytes())
    print(f"hossz: {len(pcm) / sr:.1f} mp, {sr} Hz")
    scores = window_scores(pcm, sr, args.length)

    if args.analyze or args.start is None:
        best = sorted(scores, key=lambda s: (s[1] - s[2] * 0.5))[:8]
        print(f"{'kezdet':>7} {'zajpadlo':>9} {'dinamika':>9} {'beszed%':>8}")
        for t, floor, dyn, speech in sorted(best):
            print(f"{t:7.1f} {floor:9.1f} {dyn:9.1f} {speech * 100:7.0f}%")
        if args.analyze:
            return
        args.start = min(best, key=lambda s: (s[1] - s[2] * 0.5))[0]

    start = snap_to_pause(pcm, sr, args.start)
    end = snap_to_pause(pcm, sr, start + args.length)
    clip = pcm[int(start * sr):int(end * sr)]
    clip = resample(clip, sr, TARGET_SR)
    clip = clip * (0.9 / max(1e-6, np.abs(clip).max()))
    pitch = estimate_pitch(TARGET_SR, clip)
    print(f"kivagas: {start:.1f}-{end:.1f} mp ({end - start:.1f} mp), alaphang ~{pitch:.0f} Hz")

    if args.voice:
        folder = VOICES / args.voice
        folder.mkdir(parents=True, exist_ok=True)
        write_wav(folder / "ref.wav", TARGET_SR, clip)
        SAMPLES.mkdir(exist_ok=True)
        write_wav(SAMPLES / f"{args.voice}.wav", TARGET_SR, clip)
        print(f"mentve: {folder / 'ref.wav'}")


if __name__ == "__main__":
    main()
