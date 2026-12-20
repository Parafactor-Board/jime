"""XTTS v2 HTTP server with per-voice latent caching and an on-disk audio cache."""

import hashlib
import io
import os
import re
import threading
import wave
from contextlib import closing
from pathlib import Path

import numpy as np
import torch
from anyio import CancelScope, to_thread
from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.responses import Response, StreamingResponse
from pydantic import BaseModel, Field
from TTS.api import TTS

MODEL_NAME = "tts_models/multilingual/multi-dataset/xtts_v2"
VOICES_DIR = Path(os.environ.get("TTS_VOICES_DIR", "/voices"))
CACHE_DIR = Path(os.environ.get("TTS_CACHE_DIR", "/cache"))
DEFAULT_VOICE = os.environ.get("TTS_DEFAULT_VOICE", "narrator")
DEFAULT_LANGUAGE = os.environ.get("TTS_DEFAULT_LANGUAGE", "hu")
API_KEY = os.environ.get("TTS_API_KEY", "")
AUDIO_EXTS = {".wav", ".mp3", ".flac", ".ogg"}
SENTENCE_PAUSE_S = float(os.environ.get("TTS_SENTENCE_PAUSE", "0.25"))
PCM_BLOCK = 8192
_SENTENCE_RE = re.compile(r"(?<=[.!?…])[\"'”»)]*\s+|\n+")
_CLAUSE_RE = re.compile(r"(?<=[,;:–—])\s+")

app = FastAPI(title="JiME XTTS")
_lock = threading.Lock()
_latents = {}
if not torch.cuda.is_available():
    raise RuntimeError("CUDA GPU is not available")

_device = "cuda"

print(f"PyTorch: {torch.__version__}")
print(f"CUDA: {torch.version.cuda}")
print(f"GPU: {torch.cuda.get_device_name(0)}")
print(f"GPU architectures: {torch.cuda.get_arch_list()}")
_tts = TTS(MODEL_NAME).to(_device)
_model = _tts.synthesizer.tts_model
_sample_rate = _tts.synthesizer.output_sample_rate
CACHE_DIR.mkdir(parents=True, exist_ok=True)


class SpeechRequest(BaseModel):
    text: str = Field(min_length=1, max_length=5000)
    voice: str = DEFAULT_VOICE
    language: str = DEFAULT_LANGUAGE
    speed: float = Field(1.0, ge=0.5, le=2.0)
    temperature: float = Field(0.65, ge=0.05, le=1.5)


class OpenAISpeechRequest(BaseModel):
    input: str = Field(min_length=1, max_length=5000)
    voice: str = DEFAULT_VOICE
    model: str = "xtts_v2"
    speed: float = Field(1.0, ge=0.5, le=2.0)
    response_format: str = "wav"


def check_key(authorization: str = Header(default="")):
    if API_KEY and authorization != f"Bearer {API_KEY}":
        raise HTTPException(status_code=401, detail="invalid api key")


def voice_files(voice):
    """A voice is either voices/<name>.wav or a folder voices/<name>/ with several clips."""
    folder = VOICES_DIR / voice
    if folder.is_dir():
        files = sorted(p for p in folder.iterdir() if p.suffix.lower() in AUDIO_EXTS)
    else:
        files = [p for p in (VOICES_DIR / f"{voice}{ext}" for ext in AUDIO_EXTS) if p.is_file()]
    if not files:
        raise HTTPException(status_code=404, detail=f"unknown voice: {voice}")
    return files


def list_voices():
    if not VOICES_DIR.is_dir():
        return []
    names = {p.stem for p in VOICES_DIR.iterdir() if p.suffix.lower() in AUDIO_EXTS}
    names |= {p.name for p in VOICES_DIR.iterdir() if p.is_dir()}
    return sorted(names)


def conditioning(voice):
    files = voice_files(voice)
    stamp = tuple((str(f), f.stat().st_mtime) for f in files)
    cached = _latents.get(voice)
    if cached and cached[0] == stamp:
        return cached[1], cached[2]
    gpt_cond_latent, speaker_embedding = _model.get_conditioning_latents(audio_path=[str(f) for f in files])
    _latents[voice] = (stamp, gpt_cond_latent, speaker_embedding)
    return gpt_cond_latent, speaker_embedding


def to_pcm(samples):
    return (np.clip(np.asarray(samples, dtype=np.float32), -1.0, 1.0) * 32767).astype("<i2").tobytes()


def to_wav_bytes(pcm):
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(_sample_rate)
        wf.writeframes(pcm)
    return buf.getvalue()


def _pack(parts, limit, joiner=" "):
    chunks, cur = [], ""
    for part in parts:
        if cur and len(cur) + len(joiner) + len(part) > limit:
            chunks.append(cur)
            cur = part
        else:
            cur = f"{cur}{joiner}{part}" if cur else part
    if cur:
        chunks.append(cur)
    return chunks


def split_text(text, limit):
    """Sentence splitter replacing XTTS's spaCy-based one; every chunk stays under the model's char limit."""
    chunks = []
    for sentence in (s.strip() for s in _SENTENCE_RE.split(text)):
        if not sentence:
            continue
        if len(sentence) <= limit:
            chunks.append(sentence)
            continue
        for clause in _pack(_CLAUSE_RE.split(sentence), limit):
            chunks.extend(_pack(clause.split(), limit) if len(clause) > limit else [clause])
    return chunks


def cache_path(req):
    files = voice_files(req.voice)
    voice_stamp = "|".join(f"{f.name}:{f.stat().st_mtime}" for f in files)
    key = hashlib.sha256(
        f"{MODEL_NAME}|{req.voice}|{voice_stamp}|{req.language}|{req.speed}|{req.temperature}|{req.text}".encode()
    ).hexdigest()
    return CACHE_DIR / f"{key}.wav"


def speech_chunks(req):
    limit = _model.tokenizer.char_limits.get(req.language, 250)
    chunks = split_text(req.text, limit)
    if not chunks:
        raise HTTPException(status_code=400, detail="empty text")
    return chunks


def save_audio(cache_file, pcm):
    # Both synthesis paths write under _lock; readers only ever see a complete WAV.
    audio = to_wav_bytes(pcm)
    tmp = cache_file.with_suffix(".tmp")
    tmp.write_bytes(audio)
    tmp.replace(cache_file)
    return audio


def synthesize(req: SpeechRequest):
    cache_file = cache_path(req)
    if cache_file.is_file():
        return cache_file.read_bytes(), True
    chunks = speech_chunks(req)
    pause = bytes(int(_sample_rate * SENTENCE_PAUSE_S) * 2)
    pieces = []
    with _lock:
        if cache_file.is_file():
            return cache_file.read_bytes(), True
        gpt_cond_latent, speaker_embedding = conditioning(req.voice)
        for i, chunk in enumerate(chunks):
            out = _model.inference(
                chunk,
                req.language,
                gpt_cond_latent,
                speaker_embedding,
                temperature=req.temperature,
                speed=req.speed,
                enable_text_splitting=False,
            )
            if i:
                pieces.append(pause)
            pieces.append(to_pcm(out["wav"]))
        return save_audio(cache_file, b"".join(pieces)), False


def cached_pcm(cache_file):
    with wave.open(str(cache_file), "rb") as wav:
        while pcm := wav.readframes(PCM_BLOCK // 2):
            yield pcm


def stream_pcm(req, chunks, cache_file):
    if not cache_file.is_file():
        with _lock:
            if not cache_file.is_file():
                pcm = bytearray()
                latent, embedding = conditioning(req.voice)
                for i, chunk in enumerate(chunks):
                    if i:
                        pause = bytes(int(_sample_rate * SENTENCE_PAUSE_S) * 2)
                        if pause:
                            pcm.extend(pause)
                            yield pause
                    with closing(_model.inference_stream(
                        chunk, req.language, latent, embedding, temperature=req.temperature, speed=req.speed,
                        enable_text_splitting=False,
                    )) as stream:
                        for audio in stream:
                            piece = to_pcm(audio.detach().cpu().numpy())
                            if piece:
                                pcm.extend(piece)
                                yield piece
                if pcm:
                    save_audio(cache_file, pcm)
                return
    yield from cached_pcm(cache_file)


class PcmResponse(StreamingResponse):
    def __init__(self, chunks):
        self.chunks = chunks
        super().__init__(chunks, media_type="application/octet-stream", headers={
            "X-PCM-Format": "s16le-mono", "X-Sample-Rate": str(_sample_rate), "X-Accel-Buffering": "no",
        })

    async def stream_response(self, send):
        try:
            await super().stream_response(send)
        finally:
            # A skip/disconnect must close the model generator and release the GPU lock.
            with CancelScope(shield=True):
                await to_thread.run_sync(self.chunks.close)


@app.get("/health")
def health():
    free_memory, total_memory = torch.cuda.mem_get_info(0)

    return {
        "status": "ok",
        "device": _device,
        "model": MODEL_NAME,
        "voices": list_voices(),
        "pcm_stream": True,
        "torch_version": torch.__version__,
        "cuda_version": torch.version.cuda,
        "gpu": {
            "name": torch.cuda.get_device_name(0),
            "compute_capability": ".".join(
                map(str, torch.cuda.get_device_capability(0))
            ),
            "memory_total_mb": round(total_memory / 1024**2),
            "memory_free_mb": round(free_memory / 1024**2),
            "memory_used_mb": round(
                (total_memory - free_memory) / 1024**2
            ),
            "memory_allocated_mb": round(
                torch.cuda.memory_allocated(0) / 1024**2
            ),
            "memory_reserved_mb": round(
                torch.cuda.memory_reserved(0) / 1024**2
            ),
            "architectures": torch.cuda.get_arch_list(),
        },
    }

@app.get("/voices", dependencies=[Depends(check_key)])
def voices():
    return {"voices": list_voices(), "default": DEFAULT_VOICE}


@app.post("/tts", dependencies=[Depends(check_key)])
def tts(req: SpeechRequest):
    audio, hit = synthesize(req)
    return Response(content=audio, media_type="audio/wav", headers={"X-Cache": "hit" if hit else "miss"})


@app.post("/tts/stream", dependencies=[Depends(check_key)])
def tts_stream(req: SpeechRequest):
    return PcmResponse(stream_pcm(req, speech_chunks(req), cache_path(req)))


@app.post("/v1/audio/speech", dependencies=[Depends(check_key)])
def openai_speech(req: OpenAISpeechRequest):
    if req.response_format != "wav":
        raise HTTPException(status_code=400, detail="only wav is supported")
    audio, hit = synthesize(SpeechRequest(text=req.input, voice=req.voice, speed=req.speed))
    return Response(content=audio, media_type="audio/wav", headers={"X-Cache": "hit" if hit else "miss"})
