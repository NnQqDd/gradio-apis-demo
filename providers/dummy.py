"""Parsers for the four endpoints of servers/dummy_server.py."""

import base64
from pathlib import Path

from .providers import AUDIO_SUFFIXES, Item, Provider


class DummyAudioToText(Provider):
    """Multipart audio in -> JSON ``{"text": ...}`` out."""

    def __call__(self, inputs: list[Item], queries: str, params: dict) -> str:
        audio, = self.expect(inputs, "audio")
        result = self.json_object(self.post(queries, params, files=[("file", audio)]))
        if not isinstance(result.get("text"), str):
            raise ValueError("API response has no text.")
        return result["text"].strip()


class DummyTextToAudio(Provider):
    """Form ``text`` in -> raw audio bytes out."""

    def __call__(self, inputs: list[Item], queries: str, params: dict) -> Path:
        text, = self.expect(inputs, "text")
        response = self.post(queries, params, extra_fields={"text": text})
        mime = response.headers.get("content-type", "").split(";")[0].strip().lower()
        if not mime.startswith("audio/"):
            raise ValueError(f"Expected audio from the API, got {mime or 'no content type'}.")
        return self.save_audio(response.content, AUDIO_SUFFIXES.get(mime, ".wav"))


class DummyAudioToAudio(Provider):
    """Multipart audio in -> JSON ``{"audio": <base64>, "format": "wav"}`` out."""

    def __call__(self, inputs: list[Item], queries: str, params: dict) -> Path:
        audio, = self.expect(inputs, "audio")
        return self.decode(self.json_object(self.post(queries, params, files=[("file", audio)])))

    def decode(self, result: dict) -> Path:
        try:
            content = base64.b64decode(result["audio"], validate=True)
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError("API response has no base64 audio.") from exc
        return self.save_audio(content, f".{result.get('format', 'wav')}")


class DummyAnything(DummyAudioToAudio):
    """Any number of ``file`` and ``text`` fields in -> any number of labelled audios and texts out."""

    def __call__(self, inputs: list[Item], queries: str, params: dict) -> dict[str, Item]:
        response = self.post(
            queries, params, files=[("file", item) for item in inputs if isinstance(item, Path)],
            extra_fields={"text": [item for item in inputs if isinstance(item, str)]},
        )
        outputs = self.json_object(response).get("outputs") or []
        return {out["label"]: self.decode(out) if "audio" in out else out["text"] for out in outputs}
