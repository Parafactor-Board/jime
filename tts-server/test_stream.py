"""XTTS HTTP streaming tests using small synthetic audio chunks, without loading CUDA."""

import asyncio
import importlib.util
import io
import os
import sys
import tempfile
import unittest
import wave
from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest.mock import patch

import numpy as np


class Model:
    tokenizer = SimpleNamespace(char_limits={"hu": 250})

    def __init__(self):
        self.closed = False
        self.calls = []

    def get_conditioning_latents(self, audio_path):
        return "latent", "embedding"

    def inference_stream(self, text, lang, latent, embedding, **kwargs):
        self.calls.append((text, lang, latent, embedding, kwargs))
        try:
            for samples in ([0.25, 0.5], [-0.5, 0.125]):
                yield SimpleNamespace(detach=lambda: SimpleNamespace(
                    cpu=lambda: SimpleNamespace(numpy=lambda: np.array(samples, dtype=np.float32))))
        finally:
            self.closed = True


class StreamTest(unittest.TestCase):
    def setUp(self):
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (folder / "test.wav").touch()
        self.enterContext(patch.dict(os.environ, {"TTS_CACHE_DIR": str(folder / "cache"),
                                                 "TTS_VOICES_DIR": str(folder)}))
        self.model = Model()
        torch = SimpleNamespace(__version__="stub", version=SimpleNamespace(cuda="stub"), cuda=SimpleNamespace(
            is_available=lambda: True, get_device_name=lambda _id: "stub", get_arch_list=lambda: []))
        api = ModuleType("TTS.api")
        synth = SimpleNamespace(tts_model=self.model, output_sample_rate=24000)
        api.TTS = lambda _name: SimpleNamespace(to=lambda _device: SimpleNamespace(synthesizer=synth))
        spec = importlib.util.spec_from_file_location("xtts_http", Path(__file__).with_name("server.py"))
        self.server = importlib.util.module_from_spec(spec)
        with patch.dict(sys.modules, {"torch": torch, "TTS.api": api}), patch("builtins.print"):
            spec.loader.exec_module(self.server)
        self.req = self.server.SpeechRequest(text="Indulás.", voice="test", speed=1.1, temperature=0.8)
        self.cache_file = self.server.cache_path(self.req)

    def test_sends_before_synthesis_finishes_and_saves_all_samples(self):
        response = self.server.tts_stream(self.req)
        messages = []

        async def send(message):
            messages.append(message)
            if len(messages) == 2:
                self.assertEqual(message["body"], self.server.to_pcm([0.25, 0.5]))
                self.assertFalse(self.model.closed)
                self.assertFalse(self.cache_file.exists())

        asyncio.run(response.stream_response(send))
        pcm = b"".join(m["body"] for m in messages if "body" in m)
        self.assertEqual(pcm, self.server.to_pcm([0.25, 0.5, -0.5, 0.125]))
        self.assertEqual(self.model.calls[0][-1]["speed"], 1.1)
        self.assertEqual(self.model.calls[0][-1]["temperature"], 0.8)
        wav, hit = self.server.synthesize(self.req)
        self.assertTrue(hit)
        with wave.open(io.BytesIO(wav)) as read:
            self.assertEqual(read.readframes(read.getnframes()), pcm)
        self.assertEqual(b"".join(self.server.stream_pcm(self.req, ["Indulás."], self.cache_file)), pcm)
        self.assertEqual(len(self.model.calls), 1)

    def test_disconnect_releases_model_and_does_not_cache_partial_audio(self):
        response = self.server.tts_stream(self.req)

        async def send(message):
            if message["type"] == "http.response.body":
                raise OSError("disconnected")

        with self.assertRaises(OSError):
            asyncio.run(response.stream_response(send))
        self.assertTrue(self.model.closed)
        self.assertFalse(self.server._lock.locked())
        self.assertFalse(self.cache_file.exists())


if __name__ == "__main__":
    unittest.main()
