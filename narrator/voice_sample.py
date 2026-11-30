"""Renders the same real game texts with every local Piper voice for comparison."""

import wave
from pathlib import Path

from piper import PiperVoice, SynthesisConfig

from text_clean import clean, split_story_and_instruction

ROOT = Path(__file__).resolve().parent.parent
VOICES_DIR = ROOT / "voices"
OUT_DIR = ROOT / "samples"

SAMPLES = [
    "[i]Egy magas ember, széles karimájú kalapban támaszkodik egy törött kerítésnek.[/i]\n\n"
    "Helyezz egy személyjelzőt a jelzett helyre.",
    "[i]Amikor közelebb érsz, a férfi feléd fordul, és megemeli a kalapját. - Bocsásson meg, kérem, - szólal meg. "
    "- Az én nevem Dugan. Valami összetörte a kerítésemet, és az állataim szétszéledtek. "
    "Megtenné, hogy megkeresi őket? Hálás volnék.[/i]",
    "Választási lehetőségek. Első: Természetesen. A szavamat adom. Második: Nem ígérek semmit.",
    "[i]Közelebb húzódsz, és négy farkassal találod szembe magad, melyek egy dombháton állnak feletted. "
    "Testtartásuk fenyegető, de türelmes. A legnagyobb lassan, szabályosan fújtat, "
    "míg a többiek ugrásra készen előre és hátra mozognak.[/i]",
]

STYLES = {
    "normal": SynthesisConfig(length_scale=1.0),
    "mesélős": SynthesisConfig(length_scale=1.15, noise_scale=0.7, noise_w_scale=0.9),
}


def speakable(raw):
    story, instruction = split_story_and_instruction(raw)
    if not story:
        return clean(raw)
    return f"{story}\n{instruction}" if instruction else story


def main():
    OUT_DIR.mkdir(exist_ok=True)
    text = "\n".join(speakable(s) for s in SAMPLES)
    print("Felolvasott szoveg:\n" + text + "\n")
    for model in sorted(VOICES_DIR.glob("*.onnx")):
        voice = PiperVoice.load(str(model))
        name = model.stem.split("-")[1]
        for style, cfg in STYLES.items():
            out = OUT_DIR / f"{name}_{style}.wav"
            with wave.open(str(out), "wb") as wf:
                voice.synthesize_wav(text, wf, syn_config=cfg)
            print(f"kesz: {out}")


if __name__ == "__main__":
    main()
