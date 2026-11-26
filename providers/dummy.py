"""Parsers for the three endpoints of dummy_server.py."""

import base64

from .providers import AUDIO_SUFFIXES, Provider


class DummyAudioToText(Provider):
    """Multipart audio in -> JSON ``{"text": ...}`` out."""

    def __call__(self, audio: str, queries: str, params: dict) -> str:
        result = self.json_object(self.post(queries, params, audio=audio))
        if not isinstance(result.get("text"), str):
            raise ValueError("API response has no text.")
        return result["text"].strip()


class DummyTextToAudio(Provider):
    """Form ``text`` in -> raw audio bytes out."""

    def __call__(self, text: str, queries: str, params: dict) -> str:
        response = self.post(queries, params, extra_fields={"text": text})
        mime = response.headers.get("content-type", "").split(";")[0].strip().lower()
        if not mime.startswith("audio/"):
            raise ValueError(f"Expected audio from the API, got {mime or 'no content type'}.")
        return self.save_audio(response.content, AUDIO_SUFFIXES.get(mime, ".wav"))


class DummyAudioToAudio(Provider):
    """Multipart audio in -> JSON ``{"audio": <base64>, "format": "wav"}`` out."""

    def __call__(self, audio: str, queries: str, params: dict) -> str:
        result = self.json_object(self.post(queries, params, audio=audio))
        try:
            content = base64.b64decode(result["audio"], validate=True)
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError("API response has no base64 audio.") from exc
        return self.save_audio(content, f".{result.get('format', 'wav')}")
