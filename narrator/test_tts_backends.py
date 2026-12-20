"""Tests for the voice server choice (no network: cloud backends must refuse before sending anything)."""

import io
import json
import unittest
import wave
from unittest.mock import patch

import tts_backends
from jime_narrator import Voices
from settings import Settings
from tts_backends import BACKENDS, ConsentRequired, config, create, ensure_wav, is_local_url, pcm_to_wav


class WavTest(unittest.TestCase):
    def test_pcm_becomes_wav_and_wav_stays(self):
        wav = pcm_to_wav(b"\x00\x00" * 2400)
        with wave.open(io.BytesIO(wav)) as wf:
            self.assertEqual((wf.getframerate(), wf.getnframes()), (24000, 2400))
        self.assertIs(ensure_wav(wav), wav)


class ConsentTest(unittest.TestCase):
    def test_cloud_refuses_without_consent(self):
        for name in ("openai", "elevenlabs", "azure", "google"):
            b = create(name, {"key": "x", "region": "westeurope"})
            with self.assertRaises(ConsentRequired, msg=name):
                b.synthesize("Szöveg.", "v", 0.7, "hu", 1.0)
            with self.assertRaises(ConsentRequired, msg=name):
                b.health()

    def test_own_openai_style_server_needs_consent_only_outside_the_network(self):
        self.assertFalse(create("openai_compat", {"url": "http://127.0.0.1:8880"}).needs_consent())
        self.assertFalse(create("openai_compat", {"url": "http://10.20.10.105:8880/v1"}).needs_consent())
        b = create("openai_compat", {"url": "https://tts.example.com"})
        self.assertTrue(b.needs_consent())
        with self.assertRaises(ConsentRequired):
            b.synthesize("Szöveg.", "v", 0.7, "hu", 1.0)

    def test_local_backends_need_no_consent(self):
        for name in ("xtts", "piper", "windows"):
            self.assertFalse(create(name, {}).needs_consent(), name)

    def test_is_local_url(self):
        for url in ("http://localhost:8020", "http://192.168.1.5", "http://pc.local:5000", "http://[::1]:80"):
            self.assertTrue(is_local_url(url), url)
        for url in ("https://api.openai.com", "http://8.8.8.8"):
            self.assertFalse(is_local_url(url), url)


class XttsRequestTest(unittest.TestCase):
    def test_bacs_hungarian_sends_the_same_ending_for_wav_and_pcm(self):
        xtts = create("xtts", {"url": "http://localhost:8020"})
        for text, temp in [("Helyezz egy személyjelzőt a jelzett helyre.", 0.6),
                           ("Amikor közelebb érsz, a férfi feléd fordul, és megemeli a kalapját.", 0.65)]:
            with self.subTest(text=text), patch("tts_backends._http") as wav, \
                    patch("tts_backends.urllib.request.urlopen") as stream:
                xtts.synthesize(text, "narrator_bacs", temp, "hu", 1.0)
                xtts.open_pcm(text, "narrator_bacs", temp, "hu", 1.0)
                body = wav.call_args.args[1]
                self.assertEqual(body["text"], text + "..")
                self.assertEqual(json.loads(stream.call_args.args[0].data), body)

    def test_ending_adjustment_preserves_other_voices_languages_and_punctuation(self):
        xtts = create("xtts", {})
        for text, voice, lang in [("Indulás.", "narrator", "hu"), ("Let's go.", "narrator_bacs", "en"),
                                  ("Indulás...", "narrator_bacs", "hu"), ("Indulás!", "narrator_bacs", "hu"),
                                  ("Indulás?", "narrator_bacs", "hu"), ("3.", "narrator_bacs", "hu")]:
            with self.subTest(text=text, voice=voice, lang=lang):
                self.assertEqual(xtts._body(text, voice, 0.6, lang, 1.0)["text"], text)

    def test_narrator_1_uses_verified_temperatures_without_changing_the_words(self):
        xtts = create("xtts", {"url": "http://localhost:8020"})
        for text, expected in [("Bocsásson meg, kérem.", 0.55), ("Az én nevem Dugan.", 0.52)]:
            with self.subTest(text=text), patch("tts_backends._http") as wav, \
                    patch("tts_backends.urllib.request.urlopen") as stream:
                xtts.synthesize(text, "narrator_1", 0.75, "hu", 1.0)
                xtts.open_pcm(text, "narrator_1", 0.75, "hu", 1.0)
                body = wav.call_args.args[1]
                self.assertEqual((body["text"], body["temperature"]), (text, expected))
                self.assertEqual(json.loads(stream.call_args.args[0].data), body)
                self.assertEqual(xtts._body(text, "narrator_1", 0.75, "en", 1.0)["temperature"], 0.75)
                self.assertEqual(xtts._body(text, "narrator_2", 0.75, "hu", 1.0)["temperature"], 0.75)
        self.assertEqual(xtts._body("Indulás!", "narrator_1", 0.75, "hu", 1.0)["temperature"], 0.75)


class PickVoiceTest(unittest.TestCase):
    def backend(self, langs, multilingual=False):
        b = tts_backends.Backend({})
        b.multilingual = multilingual
        b.voice_langs = dict(langs)
        b._voices = list(langs)
        return b

    def test_one_language_voices_follow_the_narration_language(self):
        b = self.backend({"hu_HU-anna": "hu", "hu_HU-imre": "hu", "en_US-amy": "en", "Ava Multilingual": None})
        self.assertEqual(b.pick_voice("hu_HU-imre", "hu"), "hu_HU-imre")
        self.assertEqual(b.pick_voice("hu_HU-imre", "en"), "en_US-amy")
        self.assertEqual(b.pick_voice("Ava Multilingual", "de"), "Ava Multilingual")
        self.assertEqual(b.pick_voice("", "hu"), "hu_HU-anna")

    def test_no_voice_of_the_language_keeps_the_choice(self):
        b = self.backend({"hu_HU-anna": "hu", "hu_HU-imre": "hu"})
        self.assertEqual(b.pick_voice("hu_HU-imre", "pl"), "hu_HU-imre")

    def test_multilingual_keeps_the_choice(self):
        b = self.backend({"narrator": None, "torp": None}, multilingual=True)
        self.assertEqual(b.pick_voice("torp", "en"), "torp")
        self.assertEqual(b.pick_voice("", "en"), "narrator")


class SettingsTest(unittest.TestCase):
    def test_config_defaults_and_xtts_fields(self):
        s = Settings()
        s.url, s.key = "http://10.0.0.2:8020", "titok"
        self.assertEqual(config(s), ("xtts", {"url": "http://10.0.0.2:8020", "key": "titok"}))
        s.tts = {"azure": {"key": "k", "region": "", "consent": True}}
        name, cfg = config(s, "azure")
        self.assertEqual(cfg, {"key": "k", "region": "westeurope", "consent": True})
        self.assertEqual(set(BACKENDS), {"xtts", "piper", "windows", "openai_compat", "openai", "elevenlabs",
                                         "azure", "google"})

    def test_voice_choices_are_kept_per_backend(self):
        s = Settings()
        s.narrator_voice, s.speech_voice, s.types = "narrator", "narrator_1", {"torp": {"voice": "torp"}}
        s.switch_backend("piper")
        self.assertEqual((s.tts_backend, s.narrator_voice, s.speech_voice, s.types), ("piper", "", "", {}))
        s.narrator_voice = "hu_HU-imre-medium"
        s.switch_backend("xtts")
        self.assertEqual((s.narrator_voice, s.types), ("narrator", {"torp": {"voice": "torp"}}))
        s.switch_backend("piper")
        self.assertEqual(s.narrator_voice, "hu_HU-imre-medium")

    def test_missing_voice_falls_back_to_one_the_server_has(self):
        s = Settings()
        s.narrator_voice, s.speech_voice = "", ""
        v = Voices(s, ["hu_HU-imre-medium", "hu_HU-anna-medium"])
        self.assertEqual(v.resolve("torp")[0], "hu_HU-anna-medium")
        s.speech_voice = "hu_HU-imre-medium"
        self.assertEqual(v.resolve("torp")[0], "hu_HU-imre-medium")


if __name__ == "__main__":
    unittest.main()
