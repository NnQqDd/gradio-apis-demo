"""Abstract provider parser: send one API request and return the bare output.

A parser is a ``Provider`` subclass referenced from config.yaml as
``package.module.ClassName``. It is constructed with the provider's ``api`` URL
and the token typed in the demo, then called as
``parser(audio_or_text, queries, params)``:

* ``audio_or_text``  path of the input audio file, or the input text
* ``queries``        URL query string, e.g. ``"a=1&b=2"``
* ``params``         dict parsed from the "parameters" JSON box

It returns the text (``*-to-text``) or a path to an audio file (``*-to-audio``).
Raise ``ValueError`` for anything the user should see as an error.

Both ``queries`` and ``params`` are always passed and ``post`` sends both in
the same request, so an API may use either one or both.
"""

import json
import mimetypes
import tempfile
from abc import ABC, abstractmethod
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

import requests

TIMEOUT = (10, 3600)
AUDIO_SUFFIXES = {
    "audio/wav": ".wav", "audio/x-wav": ".wav", "audio/wave": ".wav",
    "audio/mpeg": ".mp3", "audio/flac": ".flac", "audio/ogg": ".ogg",
}


class Provider(ABC):
    """Shared request helpers; subclasses implement ``__call__``."""

    def __init__(self, api: str, token: str = ""):
        self.api = api.strip()
        self.token = token.strip()

    @abstractmethod
    def __call__(self, data: str, queries: str, params: dict) -> str:
        """Send ``data`` (audio path or text) and return text or an audio file path."""

    # -- request helpers ---------------------------------------------------
    def url(self, queries: str = "") -> str:
        parts = urlsplit(self.api)
        if parts.scheme not in {"http", "https"} or not parts.netloc:
            raise ValueError(f"Provider api must be a full http(s) URL, got: {self.api!r}")
        query = "&".join(filter(None, [parts.query, queries.strip().lstrip("?")]))
        return urlunsplit((parts.scheme, parts.netloc, parts.path, query, ""))

    def headers(self) -> dict:
        if not self.token:
            return {}
        bearer = self.token if self.token.lower().startswith("bearer ") else f"Bearer {self.token}"
        return {"Authorization": bearer}

    @staticmethod
    def form_fields(params: dict) -> dict:
        """Form fields must be strings; nested values are JSON encoded."""
        return {k: v if isinstance(v, str) else json.dumps(v) for k, v in params.items()}

    def post(self, queries: str, params: dict, audio: str | None = None,
             extra_fields: dict | None = None) -> requests.Response:
        """POST with queries in the URL and params as form fields.

        The audio, if any, is sent as multipart field ``file``.
        """
        fields = {**self.form_fields(params), **(extra_fields or {})}
        url, headers = self.url(queries), self.headers()
        if audio is None:
            response = requests.post(url, headers=headers, data=fields, timeout=TIMEOUT)
        else:
            path = Path(audio)
            mime = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
            with path.open("rb") as handle:
                response = requests.post(
                    url, headers=headers, data=fields,
                    files={"file": (path.name, handle, mime)}, timeout=TIMEOUT,
                )
        if not response.ok:
            raise ValueError(f"API returned HTTP {response.status_code}: {response.text[:500]}")
        return response

    # -- response helpers --------------------------------------------------
    @staticmethod
    def json_object(response: requests.Response) -> dict:
        try:
            result = response.json()
        except requests.exceptions.JSONDecodeError as exc:
            raise ValueError("API did not return valid JSON.") from exc
        if not isinstance(result, dict):
            raise ValueError("Expected a JSON object from the API.")
        if result.get("error"):
            raise ValueError(str(result["error"]))
        return result

    @staticmethod
    def save_audio(content: bytes, suffix: str = ".wav") -> str:
        if not content:
            raise ValueError("API returned empty audio.")
        with tempfile.NamedTemporaryFile(delete=False, prefix="demo-", suffix=suffix) as handle:
            handle.write(content)
        return handle.name
