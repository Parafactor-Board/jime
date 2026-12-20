"""Play XTTS's mono, little-endian 16-bit PCM while the response is arriving."""

import queue
import threading

import numpy as np

PREROLL_S = 0.30


def play_pcm(chunks, rate, stop, volume, on_start, tail=0.0):
    import sounddevice as sd

    pending = queue.SimpleQueue()
    finished = threading.Event()
    remainder = b""

    def callback(outdata, _frames, _timing, _status):
        nonlocal remainder
        if stop.is_set():
            raise sd.CallbackAbort
        first = 0
        draining = False
        while first < len(outdata):
            if not remainder:
                try:
                    remainder = pending.get_nowait()
                except queue.Empty:
                    break
                if remainder is None:
                    draining = True
                    break
            size = min(len(outdata) - first, len(remainder))
            outdata[first:first + size] = remainder[:size]
            remainder = remainder[size:]
            first += size
        if first < len(outdata):
            outdata[first:] = bytes(len(outdata) - first)
        gain = float(volume())
        if first and gain != 1.0:
            samples = np.frombuffer(outdata, dtype="<i2", count=first // 2)
            samples[:] = np.clip(samples.astype(np.float32) * gain, -32768, 32767)
        if draining:
            raise sd.CallbackStop  # PortAudio plays the last buffer in full before calling finished.

    start_bytes = int(rate * PREROLL_S) * 2
    before_start = 0
    odd = b""
    started = False
    output = sd.RawOutputStream(samplerate=rate, channels=1, dtype="int16", latency="low",
                                callback=callback, finished_callback=finished.set)

    def start():
        nonlocal started
        output.start()
        started = True
        on_start()

    try:
        for data in chunks:
            if stop.is_set():
                return
            data = odd + data
            count = len(data) & ~1
            odd = data[count:]
            if count:
                pending.put(data[:count])
                if not started:
                    before_start += count
                    if before_start >= start_bytes:
                        start()
        if stop.is_set():
            return
        if odd or not before_start:
            raise ValueError("hiányos PCM hangfolyam")
        if tail:
            pending.put(bytes(int(rate * tail) * 2))
        pending.put(None)
        if not started:
            start()
        while not finished.wait(0.05):
            if stop.is_set():
                break
    finally:
        try:
            if output.active:
                output.abort()
        finally:
            output.close()
