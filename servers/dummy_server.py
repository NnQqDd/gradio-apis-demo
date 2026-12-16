"""Local stand-in API so the dummy providers work without any real service.

    POST /audio-to-text   multipart file            -> {"text": "..."}
    POST /text-to-audio   form text                 -> audio/wav bytes (one beep per word)
    POST /audio-to-audio  multipart file            -> {"audio": <base64 wav>, "format": "wav"}
    POST /anything        any number of file, text  -> {"outputs": [{"label": ..., "audio" or "text": ...}, ...]}

Start it separately with ``python servers/dummy_server.py`` (port 18765, as in config.yaml).
"""

import base64
import io
import zlib

import numpy as np
import soundfile as sf
import uvicorn
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import Response

app = FastAPI(title="Dummy audio/text API")


def flag(value) -> bool:
    return str(value).strip().lower() in {"1", "true", "yes", "on"}


def number(value, name: str, low: float, high: float) -> float:
    try:
        result = float(value)
    except (TypeError, ValueError):
        raise HTTPException(422, f"{name} must be a number.") from None
    if not low <= result <= high:
        raise HTTPException(422, f"{name} must be between {low} and {high}.")
    return result


async def read_request(request: Request) -> tuple[dict, dict]:
    """Return (form fields, merged form+query options)."""
    form = dict(await request.form())
    return form, {**form, **request.query_params}


async def read_audio(upload) -> tuple[np.ndarray, int]:
    if upload is None or isinstance(upload, str):
        raise HTTPException(422, "Send the audio as multipart field 'file'.")
    try:
        return sf.read(io.BytesIO(await upload.read()), dtype="float32", always_2d=True)
    except Exception as exc:  # soundfile raises several unrelated error types
        raise HTTPException(422, f"Could not decode audio: {exc}") from exc


def wav_bytes(samples: np.ndarray, sample_rate: int) -> bytes:
    buffer = io.BytesIO()
    sf.write(buffer, samples, sample_rate, format="WAV", subtype="PCM_16")
    return buffer.getvalue()


def audio_json(samples: np.ndarray, sample_rate: int) -> dict:
    return {"audio": base64.b64encode(wav_bytes(samples, sample_rate)).decode(), "format": "wav"}


@app.post("/audio-to-text")
async def audio_to_text(request: Request):
    form, options = await read_request(request)
    samples, sample_rate = await read_audio(form.get("file"))
    peak = float(np.abs(samples).max()) if samples.size else 0.0
    text = (
        f"Dummy transcript: {len(samples) / sample_rate:.2f} s of audio, {sample_rate} Hz, "
        f"{samples.shape[1]} channel(s), peak {peak:.2f}, language={options.get('language', 'en')}."
    )
    return {"text": text.upper() if flag(options.get("uppercase", "")) else text}


@app.post("/text-to-audio")
async def text_to_audio(request: Request):
    form, options = await read_request(request)
    words = str(form.get("text", "")).split()
    if not words:
        raise HTTPException(422, "Form field 'text' is required.")
    sample_rate = int(number(options.get("sample_rate", 16000), "sample_rate", 8000, 48000))
    seconds = number(options.get("word_seconds", 0.18), "word_seconds", 0.05, 2)
    t = np.arange(int(sample_rate * seconds)) / sample_rate
    envelope = np.hanning(t.size)
    gap = np.zeros(int(sample_rate * 0.04), dtype=np.float32)
    chunks = []
    for word in words[:500]:
        pitch = 220 * 2 ** ((zlib.crc32(word.lower().encode()) % 24) / 12)  # stable per word
        chunks += [(0.4 * envelope * np.sin(2 * np.pi * pitch * t)).astype(np.float32), gap]
    return Response(wav_bytes(np.concatenate(chunks), sample_rate), media_type="audio/wav")


@app.post("/audio-to-audio")
async def audio_to_audio(request: Request):
    form, options = await read_request(request)
    samples, sample_rate = await read_audio(form.get("file"))
    gain = number(options.get("gain", 1.0), "gain", 0, 10)
    if flag(options.get("reverse", "")):
        samples = samples[::-1]
    samples = np.clip(samples * gain, -1.0, 1.0)
    return audio_json(samples, sample_rate)


@app.post("/anything")
async def anything(request: Request):
    """Each audio comes back reversed and each text in capitals, then a summary."""
    form = await request.form()
    files, texts = form.getlist("file"), form.getlist("text")
    outputs, seconds = [], 0.0
    for i, upload in enumerate(files, 1):
        samples, sample_rate = await read_audio(upload)
        seconds += len(samples) / sample_rate
        outputs.append({"label": f"Audio {i}, reversed", **audio_json(samples[::-1], sample_rate)})
    outputs += [{"label": f"Text {i}, in capitals", "text": text.upper()} for i, text in enumerate(texts, 1)]
    summary = f"{len(files)} audio(s), {seconds:.2f} s in total, and {len(texts)} text(s)."
    return {"outputs": [*outputs, {"label": "Summary", "text": summary}]}


if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=18765)
