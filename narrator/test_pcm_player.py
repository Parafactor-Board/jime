import threading
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from jime_narrator import Player, XTTS_END_PAUSE_S
from pcm_player import play_pcm
from settings import Settings
from tts_backends import Xtts, pcm_to_wav


class CallbackStop(Exception):
    pass


class CallbackAbort(Exception):
    pass


class FakeDevice:
    def __init__(self, callback, finished_callback, **kwargs):
        self.callback = callback
        self.finished_callback = finished_callback
        self.active = False
        self.pcm = bytearray()

    def pump(self):
        block = bytearray(8)
        try:
            self.callback(block, 4, None, None)
        except CallbackStop:
            self.active = False
            self.finished_callback()
        except CallbackAbort:
            self.active = False
            self.finished_callback()
            return
        self.pcm.extend(block)

    def start(self):
        self.active = True
        self.pump()

    def abort(self):
        self.active = False

    def close(self):
        pass


class PcmTest(unittest.TestCase):
    def test_starts_before_eof_and_plays_final_samples_and_silence(self):
        def device(**kwargs):
            output.append(FakeDevice(**kwargs))
            return output[-1]

        class PumpEvent(threading.Event):
            def wait(self, timeout=None):
                output[-1].pump()
                return self.is_set()

        output = []
        began = []
        modules = {"sounddevice": SimpleNamespace(RawOutputStream=device, CallbackStop=CallbackStop,
                                                   CallbackAbort=CallbackAbort)}

        def chunks():
            pcm = b"\x04\x00" * 7
            yield pcm[:5]  # Split a PCM sample across two HTTP reads.
            yield pcm[5:]
            self.assertEqual(began, [True])
            self.assertTrue(output[0].pcm)
            yield b"\x06\x00"

        with patch.dict("sys.modules", modules), patch("pcm_player.threading", SimpleNamespace(Event=PumpEvent)):
            play_pcm(chunks(), 20, threading.Event(), lambda: 0.5, lambda: began.append(True), tail=1)
        self.assertEqual(output[0].pcm[:16], b"\x02\x00" * 7 + b"\x03\x00")
        self.assertGreaterEqual(len(output[0].pcm[16:]), 40)
        self.assertFalse(any(output[0].pcm[16:]))


class PlayerTest(unittest.TestCase):
    ITEMS = [("beszéd", "test", 0.65, "Indulás.", None)]

    def test_older_server_uses_wav_and_adds_tail(self):
        self._check_fallback(fail_stream=False)

    def test_error_before_first_audio_uses_wav_and_adds_tail(self):
        self._check_fallback(fail_stream=True)

    def _check_fallback(self, fail_stream):
        backend = Xtts({})
        backend.can_stream = fail_stream
        audio = pcm_to_wav(b"\x04\x00" * 7)
        tts = SimpleNamespace(backend=lambda: backend, fetch_with_effect=lambda *args: audio,
                              prepare_text=lambda text, raw, lang: (text, lang))
        player = Player(tts, Settings())
        self.addCleanup(player.pool.shutdown)
        with patch.object(backend, "open_pcm", side_effect=OSError("test")) as request, \
                patch.object(player, "_play") as wav:
            player._run(player.epoch, player.stop_event, self.ITEMS, False, "hu")
            wav.assert_called_once_with(audio, player.stop_event, XTTS_END_PAUSE_S)
            self.assertEqual(request.call_count, int(fail_stream))


if __name__ == "__main__":
    unittest.main()
