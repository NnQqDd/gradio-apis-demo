"""Abstract provider parser: send one API request and return what came back.

A parser is a ``Provider`` subclass referenced from config.yaml as
``package.module.ClassName``. It is constructed with the provider's ``api`` URL
and the token typed in the demo, then called as
``parser(inputs, queries, params)``:

* ``inputs``   what the user added, in the order of the page: a ``Path`` is an
  audio file, a ``str`` is text
* ``queries``  URL query string, e.g. ``"a=1&b=2"``
* ``params``   dict parsed from the "parameters" JSON box

It returns what to show, again with a ``Path`` for audio and a ``str`` for text:

* one item, or a list of any length, shown in that order
* or a dict ``{label: item}``, to also name the boxes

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

Item = Path | str  # audio | text


def kind(item: Item) -> str:
    return "audio" if isinstance(item, Path) else "text"


class Provider(ABC):
    """Shared request helpers; subclasses implement ``__call__``."""

    def __init__(self, api: str, token: str = ""):
        self.api = api.strip()
        self.token = token.strip()

    @abstractmethod
    def __call__(self, inputs: list[Item], queries: str, params: dict) -> Item | list[Item] | dict[str, Item]:
        """Send ``inputs`` and return what to show."""

    # -- request helpers ---------------------------------------------------
    @staticmethod
    def expect(inputs: list[Item], *kinds: str) -> list[Item]:
        """``inputs``, if they are exactly these kinds in this order.

        For example ``mixture, reference = self.expect(inputs, "audio", "audio")``.
        """
        got = [kind(item) for item in inputs]
        if got != list(kinds):
            raise ValueError(f"This provider needs: {', '.join(kinds)}. It got: {', '.join(got)}.")
        return inputs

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

    def post(self, queries: str, params: dict, files: list[tuple[str, Path]] = (),
             extra_fields: dict | None = None) -> requests.Response:
        """POST with queries in the URL and params as form fields.

        ``files`` are ``(form field, audio file)`` pairs. A field may repeat, and
        so may one of ``extra_fields``, by giving it a list.
        """
        uploads = [
            (field, (path.name, path.read_bytes(), mimetypes.guess_type(path.name)[0] or "application/octet-stream"))
            for field, path in files
        ]
        response = requests.post(
            self.url(queries), headers=self.headers(), timeout=TIMEOUT,
            data={**self.form_fields(params), **(extra_fields or {})}, files=uploads or None,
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
    def save_audio(content: bytes, suffix: str = ".wav") -> Path:
        if not content:
            raise ValueError("API returned empty audio.")
        with tempfile.NamedTemporaryFile(delete=False, prefix="demo-", suffix=suffix) as handle:
            handle.write(content)
        return Path(handle.name)
