"""Tests for the voice server choice (no network: cloud backends must refuse before sending anything)."""

import io
import json
import tempfile
import unittest
import wave
from pathlib import Path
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

    def test_consent_for_an_outside_server_names_its_address(self):
        """The address is set in the launcher now: a new one must not inherit the consent given for the old one."""
        old = {"consent": True, "endpoint": "https://tts.example.com"}
        self.assertTrue(create("openai_compat", {**old, "url": "https://tts.example.com/v1"}).consented())
        for cfg in ({**old, "url": "https://other.example.com"}, {"consent": True, "url": "https://tts.example.com"}):
            b = create("openai_compat", cfg)
            with self.subTest(cfg=cfg), self.assertRaises(ConsentRequired), patch("tts_backends._http") as http:
                b.synthesize("Szöveg.", "v", 0.7, "hu", 1.0)
            http.assert_not_called()
        self.assertTrue(create("openai", {"consent": True, "key": "x"}).consented())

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
    def store(self, data):
        """The launcher's shared file, as the narrator finds it."""
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        path = Path(tmp.name) / "services.json"
        path.write_text(json.dumps(data), encoding="utf-8")
        patcher = patch("service_store.STORE", path)
        patcher.start()
        self.addCleanup(patcher.stop)
        return path

    def test_address_key_and_region_come_from_the_launcher(self):
        path = self.store({"xtts": {"url": "http://10.0.0.2:8020", "key": " titok "}, "azure": {"key": "k"}})
        s = Settings()
        self.assertEqual(config(s), ("xtts", {"url": "http://10.0.0.2:8020", "key": "titok"}))
        # what an older settings file kept for itself no longer counts
        s.tts = {"azure": {"key": "regi", "region": "northeurope", "consent": True},
                 "openai_compat": {"url": "https://regi.example.com", "model": "sajat"}}
        self.assertEqual(config(s, "azure")[1], {"key": "k", "region": "westeurope", "consent": True})
        self.assertEqual(config(s, "openai_compat")[1],
                         {"url": "http://127.0.0.1:8880", "key": "", "model": "sajat", "voices": ""})
        for broken in ("{", "[]", json.dumps({"xtts": {"url": 5}, "azure": "k"})):
            path.write_text(broken, encoding="utf-8")
            self.assertEqual(config(s, "xtts")[1], {"url": "http://127.0.0.1:8020", "key": ""})
        path.unlink()
        self.assertEqual(config(s, "azure")[1], {"key": "", "region": "westeurope", "consent": True})
        self.assertEqual(set(BACKENDS), {"xtts", "piper", "windows", "openai_compat", "openai", "elevenlabs",
                                         "azure", "google"})

    def test_settings_file_keeps_no_address_or_key(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "settings.json"
            path.write_text(json.dumps({"url": "http://10.0.0.2:8020", "key": "titok", "speed": 1.1, "tts": {
                "azure": {"key": "titok2", "region": "northeurope", "consent": True}, "piper": {"models_dir": "m"}}}),
                encoding="utf-8")
            s = Settings.load(path)
            self.assertEqual((s.speed, s.tts), (1.1, {"azure": {"consent": True}, "piper": {"models_dir": "m"}}))
            s.save(path)
            saved = path.read_text(encoding="utf-8")
            self.assertNotIn("titok", saved)
            self.assertNotIn("10.0.0.2", saved)

    def test_manifest_lists_every_service_with_the_defaults_used_here(self):
        manifest = json.loads((Path(tts_backends.__file__).parents[1] / "plugin.json").read_text(encoding="utf-8"))
        declared = {s["id"]: {f["id"]: f.get("default", "") for f in s["fields"]} for s in manifest["services"]}
        used = {name: {key: default for key, _secret, default in cls.fields if key in ("url", "key", "region")}
                for name, cls in BACKENDS.items()}
        self.assertEqual(declared, {name: fields for name, fields in used.items() if fields})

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
