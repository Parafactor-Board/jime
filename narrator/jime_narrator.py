"""Live narrator: follows JimeBridge events and reads the game's texts aloud through the chosen voice server
(tts_backends: own XTTS, Piper, Windows voices, an OpenAI-style server, or a cloud service).

    python jime_narrator.py                     # live, follows the newest events_*.jsonl
    python jime_narrator.py --say "<game text>" # one-off test with raw game text
    python jime_narrator.py --replay FILE       # reads every message of a recorded events file
    python jime_narrator.py --dry-run           # prints what would be spoken, no audio

All behaviour is driven by a Settings object (settings.json), which the GUI (gui.py) edits live.
"""

import argparse
import ctypes
import io
import json
import re
import sys
import tempfile
import threading
import time
import wave
import winsound
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

import i18n
import tts_backends
from casting import VOICE_TYPES, Casting, apply_effect
from language import NarrationLanguage
from pcm_player import play_pcm
from phrases import PhraseTables
from pronounce import Lexicons
from settings import Settings
from text_clean import Segment, as_narration, choice_text, message_segments, strip_speech_tag

PLACEHOLDER = re.compile(r"^(Message(\nMessage)*|UI_[A-Z_0-9]+)$")
INTRO_FIELDS = {
    "Label_ChapterTitle": "chapter",
    "Label_AdventureTitle": "title",
    "Label_Location": "location",
    "Label_Epilogue": "epilogue",
}
_KEY_RE = re.compile(r"^[A-Z][A-Z0-9_]+$")
# Placements the map window shows exactly (tiles, explore tokens) and the empty "journey continues" popup;
# enemies and terrain it does not show.
PLACE_TILE_RE = re.compile(
    r"^((Helyezd le a \w+ lapkát a jelzett módon|Helyezz le felfedezésjelzőket)\.|Az utazásod folytatódik(\.\.\.|…))$")
AUTO_CONTINUE_FLAG = "auto_tile_continue.flag"  # JimeBridge 1.2 presses Continue on these placements
CHOICE_LABEL = re.compile(r"^Label_Choice(\d)$")
ORDINALS = ["Első", "Második", "Harmadik", "Negyedik", "Ötödik", "Hatodik"]
SENTENCE_RE = re.compile(r"(?<=[.!?…])\s+")
GROUP_WINDOW_S = 0.35
XTTS_END_PAUSE_S = 1.0  # After the utterance, not between its sentences; skip still interrupts it.
INTERRUPT_EVENTS = {"answer", "token_click", "game_reset", "map_reset"}

LOG_HOOKS = []      # callables(str) - the GUI subscribes here
SPEAKING_HOOKS = []  # callables(label, voice, effect, text) or (None, ...) when silent


def set_auto_continue(events_dir, on):
    """The players lay the tiles from the map window: the bridge may confirm the game's placement popups."""
    flag = Path(events_dir) / AUTO_CONTINUE_FLAG
    try:
        if on:
            flag.write_text("map window open\n", encoding="utf-8")
        else:
            flag.unlink(missing_ok=True)
    except OSError as e:
        log(f"automatikus folytatas jelzo nem irhato: {e}")


def _sentence(text):
    text = text.strip()
    return text if text[-1:] in ".!?…" else text + "."


def log(msg):
    line = f"{time.strftime('%H:%M:%S')} {msg}"
    if not LOG_HOOKS:
        print(line, flush=True)
    for hook in LOG_HOOKS:
        hook(line)


def _speaking(*args):
    for hook in SPEAKING_HOOKS:
        hook(*args)


class Voices:
    """Which XTTS voice, effect and temperature speaks each segment; honours the read_* switches."""

    def __init__(self, settings, available=None):
        self.s = settings
        self.available = set(available or [])
        self.casting = Casting()

    def resolve(self, vtype):
        voice, effect, temperature = VOICE_TYPES.get(vtype, (self.s.speech_voice, None, 0.75))
        if vtype == "ferfi":
            voice = self.s.speech_voice
        override = self.s.types.get(vtype) or {}
        voice = override.get("voice") or voice
        effect = override.get("effect", effect) or None
        return self.usable(voice), effect, temperature

    def usable(self, voice):
        """A voice the active server has: the asked one, else the speech or narrator voice, else its first one."""
        if not self.available or voice in self.available:
            return voice or self.s.speech_voice or self.s.narrator_voice
        for fallback in (self.s.speech_voice, self.s.narrator_voice):
            if fallback in self.available:
                return fallback
        return sorted(self.available)[0]

    def _wanted(self, seg):
        return {"narration": self.s.read_narration, "speech": self.s.read_speech,
                "instruction": self.s.read_instruction, "choice": self.s.read_choices,
                "objective": self.s.read_objectives}.get(seg.kind, True)

    def plan(self, segments, lang="hu"):
        assigned = self.casting.assign(segments)
        items = []
        prev_kind = None
        for seg, speaker, vtype in assigned:
            after_speech, prev_kind = prev_kind == "speech", seg.kind
            if after_speech and seg.kind == "narration" and self.s.drop_speech_tags and lang == "hu":
                seg = Segment(seg.kind, strip_speech_tag(seg.text))
                if not seg.text:
                    continue
            if not self._wanted(seg):
                continue
            if seg.kind == "speech":
                voice, effect, temperature = self.resolve(vtype if self.s.cast else "ferfi")
                label = f"{speaker}>{vtype}" if self.s.cast else "beszéd"
            else:
                voice, effect = self.usable(self.s.narrator_voice), None
                temperature = 0.65 if seg.kind == "narration" else 0.6
                label = seg.kind[:5]
            for sentence in SENTENCE_RE.split(seg.text):
                if sentence.strip():
                    items.append((label, voice, temperature, sentence.strip(), effect))
        return items


class TtsClient:
    """The text preparation (phrases, pronunciation) and the active voice server (settings tts_backend)."""

    def __init__(self, settings, lexicons=None, phrases=None):
        self.s = settings
        self.lexicons = lexicons
        self.phrases = phrases
        self.lock = threading.Lock()
        self._backend = None
        self._backend_key = None

    def backend(self):
        """Rebuilt whenever the choice or its settings change."""
        name, cfg = tts_backends.config(self.s)
        key = (name, json.dumps(cfg, sort_keys=True))
        with self.lock:
            if key != self._backend_key:
                self._backend, self._backend_key = tts_backends.create(name, cfg), key
            return self._backend

    def health(self):
        return self.backend().health()

    def voices(self):
        try:
            return self.backend().voices()
        except Exception as e:
            log(f"a hangszerver nem elerheto: {e}")
            return []

    def fetch_with_effect(self, text, voice, temperature, effect, raw=False, lang=None):
        return apply_effect(self.fetch(text, voice, temperature, raw=raw, lang=lang), effect)

    def prepare_text(self, text, raw, lang):
        """Use the same pronunciation, language and speed for streamed and buffered playback."""
        lang = lang or i18n.language()
        if self.phrases is not None and not raw:
            text = self.phrases.get(lang).apply(text)
        if self.lexicons is not None and not raw:
            lexicon = self.lexicons.get(lang)
            lexicon.enabled = self.s.pronounce
            text = lexicon.apply(text)
        return text, lang

    def fetch(self, text, voice, temperature, raw=False, lang=None):
        text, lang = self.prepare_text(text, raw, lang)
        backend = self.backend()
        for attempt in range(3):
            try:
                return tts_backends.ensure_wav(backend.synthesize(text, voice, temperature, lang, float(self.s.speed)))
            except tts_backends.ConsentRequired:
                raise
            except Exception as e:
                if attempt == 2:
                    raise
                log(f"TTS hiba, ujraprobalom: {e}")
                time.sleep(1 + attempt)


def set_device_volume(volume):
    """Process-wide wave-out volume (0..1); applies immediately, also to the sentence being played."""
    level = int(max(0.0, min(1.0, volume)) * 0xFFFF)
    try:
        ctypes.windll.winmm.waveOutSetVolume(0, level | (level << 16))
    except Exception:
        pass


class Player:
    """Plays one utterance at a time; a new utterance or stop() cancels the current one."""

    def __init__(self, tts, settings, dry_run=False, sequential=False):
        self.tts = tts
        self.s = settings
        self.dry_run = dry_run
        self.sequential = sequential
        self.thread = None
        self.pool = ThreadPoolExecutor(max_workers=2)
        self.lock = threading.Lock()
        self.epoch = 0
        self.stop_event = threading.Event()
        self.tmp_dir = Path(tempfile.mkdtemp(prefix="jime_narrator_"))
        self.counter = 0

    def say(self, items, raw=False, lang=None):
        """raw=True sends the text without the pronunciation lexicon (GUI listening tests); lang: see TtsClient.fetch."""
        if not items or (self.s.paused and not self.sequential):
            return
        if self.sequential:
            self.wait_idle()
        with self.lock:
            self.epoch += 1
            epoch = self.epoch
            self._halt()
            self.stop_event = threading.Event()
            stop = self.stop_event
            self.thread = threading.Thread(target=self._run, args=(epoch, stop, items, raw, lang), daemon=True)
            self.thread.start()

    def stop(self):
        with self.lock:
            self.epoch += 1
            self._halt()
            _speaking(None, None, None, None)

    def _halt(self):
        self.stop_event.set()
        if not self.dry_run:
            winsound.PlaySound(None, 0)

    def _run(self, epoch, stop, items, raw, lang):
        futures = {}

        def prefetch(first, end=None):
            for i in range(first, len(items) if end is None else min(end, len(items))):
                if stop.is_set():
                    break
                _, voice, temp, text, effect = items[i]
                futures[i] = self.pool.submit(self.tts.fetch_with_effect, text, voice, temp, effect, raw, lang)

        def report(item):
            label, voice, _, text, effect = item
            with self.lock:
                if not stop.is_set():
                    _speaking(label, voice, effect, text)

        try:
            backend = None if self.dry_run else self.tts.backend()
            xtts = isinstance(backend, tts_backends.Xtts)
            stream_first = xtts and backend.can_stream and not items[0][4]
            if not self.dry_run and not stream_first:
                prefetch(0)
            for i, item in enumerate(items):
                if stop.is_set() or epoch != self.epoch:
                    break
                label, voice, _, text, effect = item
                log(f"  [{label}:{voice}{'+' + effect if effect else ''}] {text}")
                if self.dry_run:
                    continue
                tail = XTTS_END_PAUSE_S if xtts and i == len(items) - 1 else 0
                if i == 0 and stream_first:
                    def started():
                        report(item)
                        prefetch(1, 2)

                    if self._play_xtts_stream(backend, item, raw, lang, stop, started, tail):
                        continue
                    stream_first = False
                    prefetch(0)
                if stop.is_set():
                    break
                wav = futures[i].result()
                if stop.is_set() or epoch != self.epoch:
                    break
                if stream_first:
                    prefetch(i + 1, i + 2)
                report(item)
                self._play(wav, stop, tail)
        except Exception as e:
            log(f"lejatszasi hiba: {e}")
        finally:
            for f in futures.values():
                f.cancel()
            with self.lock:
                if epoch == self.epoch:
                    _speaking(None, None, None, None)

    def _play_xtts_stream(self, backend, item, raw, lang, stop, on_start, tail):
        _, voice, temp, text, _ = item
        started = False

        def begin():
            nonlocal started
            started = True
            on_start()

        try:
            text, lang = self.tts.prepare_text(text, raw, lang)
            if stop.is_set():
                return True
            with backend.open_pcm(text, voice, temp, lang, float(self.s.speed)) as response:
                rate = int(response.headers.get("X-Sample-Rate", 0))
                if response.headers.get("X-PCM-Format") != "s16le-mono" or not 8000 <= rate <= 48000:
                    raise ValueError("ismeretlen XTTS hangformátum")
                if not stop.is_set():
                    play_pcm(iter(lambda: response.read1(8192), b""), rate, stop, lambda: self.s.volume, begin, tail)
            return True
        except Exception as e:
            if stop.is_set():
                return True
            if started:
                raise  # Never read the start of a partially played sentence a second time.
            log(f"XTTS hangfolyam nem indult, visszavaltas WAV-ra: {e}")
            return False

    def _play(self, wav, stop, tail=0.0):
        with wave.open(io.BytesIO(wav)) as wf:
            sr, width, channels = wf.getframerate(), wf.getsampwidth(), wf.getnchannels()
            frames = wf.readframes(wf.getnframes())
        if tail:
            frames += bytes(int(sr * tail) * width * channels)
        duration = len(frames) / float(sr * width * channels)
        gain = max(1.0, float(self.s.volume))
        if gain > 1.0 and width == 2:
            pcm = np.frombuffer(frames, dtype=np.int16).astype(np.float32) * gain
            frames = np.clip(pcm, -32768, 32767).astype(np.int16).tobytes()
        buf = io.BytesIO()
        with wave.open(buf, "wb") as out:
            out.setnchannels(channels)
            out.setsampwidth(width)
            out.setframerate(sr)
            out.writeframes(frames)
        with self.lock:
            if stop.is_set():
                return
            set_device_volume(self.s.volume)
            self.counter += 1
            path = self.tmp_dir / f"u{self.counter % 4}.wav"
            path.write_bytes(buf.getvalue())
            winsound.PlaySound(str(path), winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT)
        stop.wait(duration + 0.05)  # stop()/say() own the purge, so an old thread can't purge a new sound.

    def wait_idle(self):
        """Blocks until the current utterance is finished (used by --replay / --say)."""
        if self.thread is not None:
            self.thread.join()


class Narrator:
    """Groups popup texts that arrive together (body + choice buttons) and speaks them."""

    def __init__(self, player, voices, settings):
        self.player = player
        self.voices = voices
        self.s = settings
        self.body = None
        self.choices = {}
        self.deadline = None
        self.last_spoken = ("", 0.0)
        self.last_segments = []
        self.last_objective = None
        self.cutscene_title = None
        self.intro = None
        self.intro_deadline = None
        self.language = NarrationLanguage(settings)

    @property
    def lang(self):
        return self.language.current()

    def on_event(self, ev):
        kind, label, text = ev.get("type"), ev.get("label") or "", ev.get("text") or ""
        if kind in ("message", "ui_text", "objective") and text:
            found = self.language.observe(text)
            if found:
                log(f"felolvasas nyelve: {found}")
        if kind in INTERRUPT_EVENTS:
            self.cutscene_title = None
            pending_intro = self.intro is not None
            if self.body or self.choices:
                self.flush()
            if pending_intro:
                self.flush_intro()
            self.player.stop()
            return
        if kind == "ui_text":
            field = INTRO_FIELDS.get(label)
            if field:
                self._note_intro(field, text)
            elif label == "Cutscene_Title":
                if self.intro is not None:
                    self._note_intro("cutscene_title", text)
                else:
                    self.cutscene_title = text.strip()
            elif label == "Cutscene_Text":
                if self.intro is not None:
                    self._note_intro("cutscene_body", text)
                else:
                    self.speak_cutscene(text)
            return
        if kind == "objective":
            if text and text != self.last_objective and "nincs cél" not in text:
                self.last_objective = text
                self.speak([Segment("objective", i18n._("Új cél: ", self.lang) + choice_text(text, self.lang))])
            return
        if kind != "message" or not text or PLACEHOLDER.match(text):
            return
        if label == "Label_Message":
            if self.body is not None:
                self.flush()
            self.body = text
        else:
            m = CHOICE_LABEL.match(label)
            if not m:
                return
            self.choices[int(m.group(1))] = text
        self.deadline = time.monotonic() + GROUP_WINDOW_S

    def tick(self):
        if self.deadline and time.monotonic() >= self.deadline:
            self.flush()
        if self.intro_deadline and time.monotonic() >= self.intro_deadline:
            self.flush_intro()

    def _note_intro(self, key, text):
        text = (text or "").strip()
        if not text or PLACEHOLDER.match(text) or _KEY_RE.match(text):
            return
        if self.intro is None:
            self.intro = {}
        self.intro[key] = text
        self.intro_deadline = time.monotonic() + GROUP_WINDOW_S

    def flush(self):
        body, choices = self.body, self.choices
        self.body, self.choices, self.deadline = None, {}, None
        lang = self.lang
        segments = message_segments(body, lang) if body else []
        if getattr(self.s, "map_window", False):
            segments = [s for s in segments if not (s.kind == "instruction" and PLACE_TILE_RE.match(s.text))]
        options = [choice_text(choices[i], lang) for i in sorted(choices)]
        options = [o for o in options if o]
        if len(options) > 1:
            segments.append(Segment("choice", i18n._("Választási lehetőségek.", lang)))
            for i, option in enumerate(options):
                ordinal = i18n._(ORDINALS[min(i, len(ORDINALS) - 1)], lang)
                segments.append(Segment("choice", f"{ordinal}: {option}"))
        self._queue(segments)

    def speak_cutscene(self, body):
        title, self.cutscene_title = self.cutscene_title, None
        segments = []
        if title:
            segments.append(Segment("narration", _sentence(title)))
        segments.extend(as_narration(body, self.lang))
        self._queue(segments)

    def flush_intro(self):
        intro = self.intro or {}
        self.intro, self.intro_deadline = None, None
        segments = []
        for key in ("chapter", "title", "location"):
            if intro.get(key):
                segments.append(Segment("narration", _sentence(intro[key])))
        if intro.get("epilogue"):
            segments.extend(as_narration(intro["epilogue"], self.lang))
        if intro.get("cutscene_title"):
            segments.append(Segment("narration", _sentence(intro["cutscene_title"])))
        if intro.get("cutscene_body"):
            segments.extend(as_narration(intro["cutscene_body"], self.lang))
        self._queue(segments)

    def _queue(self, segments):
        if not segments:
            return
        key = "\n".join(s.text for s in segments)
        if key == self.last_spoken[0] and time.monotonic() - self.last_spoken[1] < 3:
            return
        self.last_spoken = (key, time.monotonic())
        self.last_segments = segments
        log(f"uj szoveg ({len(segments)} szakasz)")
        self.speak(segments)

    def speak(self, segments):
        lang = self.lang
        self.player.say(self.voices.plan(segments, lang), lang=lang)

    def repeat(self):
        if self.last_segments:
            log("ismetles")
            self.speak(self.last_segments)


class Follower:
    """Tails the newest events_*.jsonl and switches when the game starts a new session file."""

    def __init__(self, events_dir, from_start=False):
        self.dir = Path(events_dir)
        self.from_start = from_start
        self.path = None
        self.offset = 0
        self.partial = b""

    def _newest(self):
        files = sorted(self.dir.glob("events_*.jsonl"))
        return files[-1] if files else None

    def poll(self):
        newest = self._newest()
        if newest is None:
            return []
        if newest != self.path:
            first = self.path is None
            self.path = newest
            self.partial = b""
            self.offset = 0 if (self.from_start or not first) else newest.stat().st_size
            log(f"kovetett fajl: {newest.name}")
        size = self.path.stat().st_size
        if size < self.offset:
            self.offset = 0
        if size == self.offset:
            return []
        with open(self.path, "rb") as fh:
            fh.seek(self.offset)
            chunk = fh.read(size - self.offset)
        self.offset = size
        data = self.partial + chunk
        lines = data.split(b"\n")
        self.partial = lines.pop()
        events = []
        for line in lines:
            try:
                events.append(json.loads(line.decode("utf-8")))
            except ValueError:
                continue
        return events


class Engine:
    """Everything wired together; run() follows the game until stop() (used by the CLI and the GUI)."""

    def __init__(self, settings, dry_run=False, sequential=False):
        self.s = settings
        self.lexicons = Lexicons()
        self.phrases = PhraseTables()
        self.tts = TtsClient(settings, self.lexicons, self.phrases)
        self.voices = Voices(settings, [] if dry_run else self.tts.voices())
        self.player = Player(self.tts, settings, dry_run=dry_run, sequential=sequential)
        self.narrator = Narrator(self.player, self.voices, settings)
        self.follower = None
        self.running = threading.Event()

    def refresh_voices(self):
        voices = self.tts.voices()
        self.voices.available = set(voices)
        return voices

    def run(self, from_start=False):
        self.follower = Follower(self.s.events_dir, from_start=from_start)
        self.running.set()
        log(f"mesélő fut: {self.s.url}, hang: {self.s.narrator_voice}, beszéd: {self.s.speech_voice}")
        while self.running.is_set():
            try:
                for ev in self.follower.poll():
                    self.narrator.on_event(ev)
                self.narrator.tick()
            except Exception as e:
                log(f"hiba az esemenyek feldolgozasaban: {e}")
            time.sleep(0.1)

    def stop(self):
        self.running.clear()
        self.player.stop()


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    s = Settings.load()
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default=s.url)
    ap.add_argument("--key", default=s.key)
    ap.add_argument("--voice", default=s.narrator_voice)
    ap.add_argument("--speech-voice", default=s.speech_voice)
    ap.add_argument("--events-dir", default=s.events_dir)
    ap.add_argument("--from-start", action="store_true", help="also read events already in the file")
    ap.add_argument("--objectives", action="store_true", default=s.read_objectives, help="also read objective updates")
    ap.add_argument("--no-cast", action="store_true", help="every character speaks with --speech-voice")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--say")
    ap.add_argument("--replay")
    args = ap.parse_args()
    s.url, s.key, s.narrator_voice, s.speech_voice = args.url, args.key, args.voice, args.speech_voice
    s.events_dir, s.read_objectives, s.paused = args.events_dir, args.objectives, False
    if args.no_cast:
        s.cast = False

    offline = bool(args.say or args.replay)
    engine = Engine(s, dry_run=args.dry_run, sequential=offline)

    if args.say:
        engine.narrator.language.observe(args.say)
        engine.narrator.speak(message_segments(args.say, engine.narrator.lang))
        engine.player.wait_idle()
        return

    if args.replay:
        with open(args.replay, encoding="utf-8") as fh:
            for line in fh:
                try:
                    ev = json.loads(line)
                except ValueError:
                    continue
                if ev.get("type") not in INTERRUPT_EVENTS:
                    engine.narrator.on_event(ev)
        engine.narrator.flush()
        engine.narrator.flush_intro()
        engine.player.wait_idle()
        return

    try:
        engine.run(from_start=args.from_start)
    except KeyboardInterrupt:
        engine.stop()


if __name__ == "__main__":
    main()
