"""Voice servers the narrator reads through; settings "tts_backend" picks the active one.

    xtts           own XTTS server (tts-server/): /tts and /health
    piper          Piper voice models on this machine (voices/*.onnx), the text stays on the PC
    windows        the voices installed in Windows (System.Speech / SAPI), the text stays on the PC
    openai_compat  an OpenAI-style /v1/audio/speech server of your own (Kokoro, AllTalk, openedai-speech)
    openai, elevenlabs, azure, google   cloud services: the game's texts leave the PC, so they only read
                   aloud after the user's consent (settings tts[<name>]["consent"])

The address, key and region of a service are not the narrator's settings: they come from the launcher's shared
store (service_store), where every game finds the same ones.

Every backend returns 16-bit PCM WAV bytes; its voice names go to the Hangok tab.
"""

import base64
import io
import ipaddress
import json
import os
import subprocess
import tempfile
import threading
import urllib.error
import urllib.parse
import urllib.request
import wave
from pathlib import Path
from xml.sax.saxutils import escape

import service_store
from casting import OUTPUT_SR, _ffmpeg

HERE = Path(__file__).resolve().parent
PIPER_DIR = HERE.parent / "voices"
WINDOWS_SCRIPT = HERE / "windows_tts.ps1"
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


class ConsentRequired(RuntimeError):
    """A cloud backend was asked to read before the user agreed to send the game's texts there."""


def pcm_to_wav(pcm, rate=OUTPUT_SR, channels=1, width=2):
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(channels)
        wf.setsampwidth(width)
        wf.setframerate(rate)
        wf.writeframes(pcm)
    return buf.getvalue()


def ensure_wav(data):
    """16-bit PCM WAV as it is; anything else (mp3, float or streamed WAV) through ffmpeg."""
    try:
        with wave.open(io.BytesIO(data)) as wf:
            if wf.getsampwidth() == 2 and 0 < wf.getnframes() < 0x7FFFFFFF:
                return data
    except (wave.Error, EOFError):
        pass
    proc = subprocess.run([_ffmpeg(), "-hide_banner", "-loglevel", "error", "-i", "pipe:0",
                           "-ar", str(OUTPUT_SR), "-ac", "1", "-f", "s16le", "pipe:1"],
                          input=data, capture_output=True, timeout=30, creationflags=NO_WINDOW)
    if proc.returncode != 0 or not proc.stdout:
        raise RuntimeError("a hangszerver valasza nem hang: " + data[:120].decode("utf-8", "replace"))
    return pcm_to_wav(proc.stdout)


def is_local_url(url):
    """Loopback or private network address (the text does not leave the home network)."""
    host = urllib.parse.urlparse(url).hostname or ""
    if host in ("localhost", ""):
        return True
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return host.endswith((".local", ".lan", ".home.arpa"))
    return ip.is_loopback or ip.is_private or ip.is_link_local


def _http(url, body=None, headers=None, timeout=120):
    data = json.dumps(body).encode() if isinstance(body, (dict, list)) else body
    req = urllib.request.Request(url, data=data, method="POST" if data is not None else "GET")
    if isinstance(body, (dict, list)):
        req.add_header("Content-Type", "application/json")
    for k, v in (headers or {}).items():
        req.add_header(k, v)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.read()
    except urllib.error.HTTPError as e:
        detail = e.read()[:200].decode("utf-8", "replace")
        raise RuntimeError(f"HTTP {e.code}: {detail}") from None


def _lang2(code):
    return (code or "").replace("_", "-").split("-")[0].lower() or None


class Backend:
    name = ""
    cloud = False          # the text leaves the PC
    multilingual = True    # one voice reads every language; otherwise a voice of the narration language is chosen
    fields = ()            # (key, secret, default); url, key and region come from the launcher's store

    def __init__(self, cfg):
        self.cfg = cfg
        self.voice_langs = {}   # voice -> language code, None = speaks every language
        self._voices = None

    def needs_consent(self):
        return self.cloud

    def consented(self):
        return bool(self.cfg.get("consent"))

    def check_consent(self):
        if self.needs_consent() and not self.consented():
            raise ConsentRequired("felhos hangszerver: a Beallitasok fulon hozzajarulas kell a felolvasashoz")

    def _need(self, key):
        value = (self.cfg.get(key) or "").strip()
        if not value:
            raise RuntimeError(f"hianyzo beallitas: {key}")
        return value

    def list_voices(self):
        raise NotImplementedError

    def voices(self):
        self._voices = list(self.list_voices())
        return self._voices

    def health(self):
        self.check_consent()
        return {"device": self.name, "voices": self.voices()}

    def pick_voice(self, voice, lang):
        """The chosen voice, or for one-language voices the first voice of the narration language."""
        if self._voices is None:
            try:
                self.voices()
            except Exception:
                self._voices = []
        if self.multilingual or not self._voices:
            return voice or (self._voices[0] if self._voices else voice)
        if voice in self._voices and self.voice_langs.get(voice) in (lang, None):
            return voice
        same = [v for v in self._voices if self.voice_langs.get(v) in (lang, None)]
        return same[0] if same else (voice if voice in self._voices else self._voices[0])

    def synthesize(self, text, voice, temperature, lang, speed):
        raise NotImplementedError


class Xtts(Backend):
    name = "xtts"
    fields = (("url", False, "http://127.0.0.1:8020"), ("key", True, ""))
    can_stream = False  # Enabled by the health check only on servers advertising the PCM endpoint.
    # These lines had invented openings with narrator_1's usual temperature.
    # A single lower value still produced an extra word on one of the two lines.
    _hu_narrator_1_temperature = {
        "Bocsásson meg, kérem.": 0.55,
        "Az én nevem Dugan.": 0.52,
    }

    def _headers(self):
        return {"Authorization": f"Bearer {self.cfg['key']}"} if self.cfg.get("key") else {}

    def _url(self, path):
        return self._need("url").rstrip("/") + path

    def health(self):
        h = json.loads(_http(self._url("/health"), headers=self._headers(), timeout=5).decode("utf-8"))
        self._voices = list(h.get("voices", []))
        self.can_stream = h.get("pcm_stream") is True
        return h

    def list_voices(self):
        return self.health().get("voices", [])

    def _body(self, text, voice, temperature, lang, speed):
        # This Hungarian voice can swallow the last syllable at a plain full stop.
        # Use the same ending for both request paths; only the spoken text changes.
        if _lang2(lang) == "hu":
            if voice == "narrator_bacs":
                ending = text.rstrip()
                if len(ending) >= 2 and ending.endswith(".") and ending[-2].isalpha():
                    text = ending + ".." + text[len(ending):]
            elif voice == "narrator_1":
                temperature = self._hu_narrator_1_temperature.get(text, temperature)
        return {"text": text, "voice": voice, "temperature": temperature, "language": lang, "speed": round(speed, 2)}

    def synthesize(self, text, voice, temperature, lang, speed):
        return _http(self._url("/tts"), self._body(text, voice, temperature, lang, speed), self._headers())

    def open_pcm(self, text, voice, temperature, lang, speed):
        body = json.dumps(self._body(text, voice, temperature, lang, speed)).encode()
        request = urllib.request.Request(self._url("/tts/stream"), body,
                                         {"Content-Type": "application/json", **self._headers()})
        return urllib.request.urlopen(request, timeout=15)


class Piper(Backend):
    name = "piper"
    multilingual = False
    fields = (("models_dir", False, str(PIPER_DIR)),)
    _loaded = {}
    _lock = threading.Lock()

    def _dir(self):
        return Path(self.cfg.get("models_dir") or PIPER_DIR)

    def list_voices(self):
        models = sorted(p for p in self._dir().glob("*.onnx") if p.with_suffix(".onnx.json").is_file())
        if not models:
            raise RuntimeError(f"nincs Piper hangmodell (.onnx + .onnx.json) itt: {self._dir()}")
        self.voice_langs = {p.stem: _lang2(p.stem) for p in models}
        return [p.stem for p in models]

    def health(self):
        return {"device": f"Piper ({self._dir()})", "voices": self.voices()}

    def _voice(self, name):
        from piper import PiperVoice
        path = self._dir() / f"{name}.onnx"
        with self._lock:
            if path not in self._loaded:
                self._loaded[path] = (PiperVoice.load(path), threading.Lock())
            return self._loaded[path]

    def synthesize(self, text, voice, temperature, lang, speed):
        from piper import SynthesisConfig
        model, lock = self._voice(self.pick_voice(voice, lang))
        buf = io.BytesIO()
        with lock, wave.open(buf, "wb") as wf:
            model.synthesize_wav(text, wf, syn_config=SynthesisConfig(length_scale=1.0 / max(0.5, speed)))
        return buf.getvalue()


class WindowsVoices(Backend):
    """System.Speech in one long-running hidden PowerShell (windows_tts.ps1), one request at a time."""
    name = "windows"
    multilingual = False
    _proc = None
    _lock = threading.Lock()

    def _ask(self, request):
        cls = type(self)
        with cls._lock:
            if cls._proc is None or cls._proc.poll() is not None:
                cls._proc = subprocess.Popen(
                    ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(WINDOWS_SCRIPT)],
                    stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, creationflags=NO_WINDOW)
            proc = cls._proc
            proc.stdin.write((json.dumps(request) + "\n").encode("ascii"))
            proc.stdin.flush()
            line = proc.stdout.readline().decode("utf-8", "replace").lstrip("\ufeff").strip()
        if not line:
            raise RuntimeError("a Windows beszedmotor nem valaszol")
        answer = json.loads(line)
        if not answer.get("ok"):
            raise RuntimeError(f"Windows beszed: {answer.get('error')}")
        return answer

    def list_voices(self):
        found = self._ask({"cmd": "voices"}).get("voices") or []
        found = [found] if isinstance(found, dict) else found
        if not found:
            raise RuntimeError("nincs telepitett Windows hang")
        self.voice_langs = {v["name"]: _lang2(v.get("culture")) for v in found}
        return [v["name"] for v in found]

    def health(self):
        return {"device": "Windows", "voices": self.voices()}

    def synthesize(self, text, voice, temperature, lang, speed):
        fd, path = tempfile.mkstemp(prefix="jime_win_", suffix=".wav")
        try:
            os.close(fd)
            rate = max(-10, min(10, round((speed - 1.0) * 10)))
            self._ask({"cmd": "say", "text": text, "voice": self.pick_voice(voice, lang), "rate": rate, "out": path})
            return Path(path).read_bytes()
        finally:
            Path(path).unlink(missing_ok=True)


OPENAI_VOICES = ["alloy", "ash", "ballad", "coral", "echo", "fable", "nova", "onyx", "sage", "shimmer", "verse"]


class OpenAICompat(Backend):
    name = "openai_compat"
    fields = (("url", False, "http://127.0.0.1:8880"), ("key", True, ""), ("model", False, "kokoro"),
              ("voices", False, ""))

    def _base(self):
        base = self._need("url").rstrip("/")
        return base[:-3] if base.endswith("/v1") else base

    def needs_consent(self):
        return not is_local_url(self._base())

    def consented(self):
        """The address is set in the launcher, so the consent names the server it was given for."""
        return bool(self.cfg.get("consent")) and self.cfg.get("endpoint") == self._base()

    def _headers(self):
        return {"Authorization": f"Bearer {self.cfg['key']}"} if self.cfg.get("key") else {}

    def list_voices(self):
        listed = [v.strip() for v in (self.cfg.get("voices") or "").split(",") if v.strip()]
        if listed:
            return listed
        try:
            data = json.loads(_http(self._base() + "/v1/audio/voices", headers=self._headers(), timeout=5))
        except Exception:
            return OPENAI_VOICES
        found = data.get("voices", data) if isinstance(data, dict) else data
        return [v if isinstance(v, str) else v.get("id") or v.get("name") for v in found] or OPENAI_VOICES

    def health(self):
        self.check_consent()
        return {"device": self._base(), "voices": self.voices()}

    def synthesize(self, text, voice, temperature, lang, speed):
        self.check_consent()
        body = {"model": self.cfg.get("model") or "tts-1", "input": text, "voice": self.pick_voice(voice, lang),
                "response_format": "wav", "speed": round(speed, 2)}
        return _http(self._base() + "/v1/audio/speech", body, self._headers())


class OpenAI(OpenAICompat):
    name = "openai"
    cloud = True
    fields = (("key", True, ""), ("model", False, "gpt-4o-mini-tts"), ("voices", False, ""))

    def _base(self):
        return "https://api.openai.com"

    def needs_consent(self):
        return True

    def consented(self):
        return bool(self.cfg.get("consent"))

    def _headers(self):
        return {"Authorization": f"Bearer {self._need('key')}"}

    def list_voices(self):
        listed = [v.strip() for v in (self.cfg.get("voices") or "").split(",") if v.strip()]
        return listed or OPENAI_VOICES

    def health(self):
        self.check_consent()
        self._need("key")
        return {"device": "OpenAI", "voices": self.voices()}


class ElevenLabs(Backend):
    name = "elevenlabs"
    cloud = True
    fields = (("key", True, ""), ("model", False, "eleven_multilingual_v2"))
    API = "https://api.elevenlabs.io"

    def __init__(self, cfg):
        super().__init__(cfg)
        self.ids = {}

    def _headers(self):
        return {"xi-api-key": self._need("key")}

    def list_voices(self):
        data = json.loads(_http(self.API + "/v1/voices", headers=self._headers(), timeout=10))
        self.ids = {v["name"]: v["voice_id"] for v in data.get("voices", [])}
        return list(self.ids)

    def health(self):
        self.check_consent()
        return {"device": "ElevenLabs", "voices": self.voices()}

    def synthesize(self, text, voice, temperature, lang, speed):
        self.check_consent()
        voice = self.pick_voice(voice, lang)
        voice_id = self.ids.get(voice, voice)
        body = {"text": text, "model_id": self.cfg.get("model") or "eleven_multilingual_v2",
                "voice_settings": {"speed": max(0.7, min(1.2, round(speed, 2)))}}
        url = f"{self.API}/v1/text-to-speech/{urllib.parse.quote(voice_id)}?output_format=pcm_{OUTPUT_SR}"
        return pcm_to_wav(_http(url, body, self._headers()))


class Azure(Backend):
    name = "azure"
    cloud = True
    multilingual = False
    fields = (("key", True, ""), ("region", False, "westeurope"))

    def __init__(self, cfg):
        super().__init__(cfg)
        self.locales = {}

    def _host(self):
        return f"https://{self._need('region')}.tts.speech.microsoft.com"

    def _headers(self):
        return {"Ocp-Apim-Subscription-Key": self._need("key"), "User-Agent": "jime-utitars"}

    def list_voices(self):
        data = json.loads(_http(self._host() + "/cognitiveservices/voices/list", headers=self._headers(), timeout=10))
        self.locales = {v["ShortName"]: v.get("Locale", "") for v in data}
        self.voice_langs = {name: None if "Multilingual" in name else _lang2(loc) for name, loc in self.locales.items()}
        return sorted(self.locales)

    def health(self):
        self.check_consent()
        return {"device": f"Azure ({self.cfg.get('region')})", "voices": self.voices()}

    def synthesize(self, text, voice, temperature, lang, speed):
        self.check_consent()
        voice = self.pick_voice(voice, lang)
        locale = self.locales.get(voice) or lang
        rate = f"{round((speed - 1.0) * 100):+d}%"
        ssml = (f"<speak version='1.0' xml:lang='{locale}'><voice name='{escape(voice)}'>"
                f"<prosody rate='{rate}'>{escape(text)}</prosody></voice></speak>").encode("utf-8")
        headers = dict(self._headers(), **{"Content-Type": "application/ssml+xml",
                                           "X-Microsoft-OutputFormat": "riff-24khz-16bit-mono-pcm"})
        return _http(self._host() + "/cognitiveservices/v1", ssml, headers)


class Google(Backend):
    name = "google"
    cloud = True
    multilingual = False
    fields = (("key", True, ""),)
    API = "https://texttospeech.googleapis.com/v1"

    def __init__(self, cfg):
        super().__init__(cfg)
        self.codes = {}

    def _key(self):
        return urllib.parse.quote(self._need("key"))

    def list_voices(self):
        data = json.loads(_http(f"{self.API}/voices?key={self._key()}", timeout=10))
        self.codes = {v["name"]: (v.get("languageCodes") or [""])[0] for v in data.get("voices", [])}
        self.voice_langs = {name: _lang2(code) for name, code in self.codes.items()}
        return sorted(self.codes)

    def health(self):
        self.check_consent()
        return {"device": "Google Cloud", "voices": self.voices()}

    def synthesize(self, text, voice, temperature, lang, speed):
        self.check_consent()
        voice = self.pick_voice(voice, lang)
        body = {"input": {"text": text}, "voice": {"languageCode": self.codes.get(voice) or lang, "name": voice},
                "audioConfig": {"audioEncoding": "LINEAR16", "sampleRateHertz": OUTPUT_SR,
                                "speakingRate": round(speed, 2)}}
        data = json.loads(_http(f"{self.API}/text:synthesize?key={self._key()}", body))
        return base64.b64decode(data["audioContent"])


BACKENDS = {cls.name: cls for cls in (Xtts, Piper, WindowsVoices, OpenAICompat, OpenAI, ElevenLabs, Azure, Google)}


def config(settings, name=None):
    """Settings of a backend with the defaults filled in, and its address, key and region from the launcher's store."""
    name = name if name in BACKENDS else (settings.tts_backend if settings.tts_backend in BACKENDS else "xtts")
    cfg = {key: default for key, _secret, default in BACKENDS[name].fields}
    cfg.update({k: v for k, v in (settings.tts.get(name) or {}).items()
                if v not in (None, "") and k not in service_store.SHARED})
    for key in service_store.SHARED:
        if key in cfg:
            cfg[key] = service_store.value(name, key, cfg[key])
    return name, cfg


def create(name, cfg):
    return BACKENDS[name](cfg)
