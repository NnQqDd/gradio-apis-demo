# Gradio demo for audio and text APIs

One page for any HTTP API that takes audios and texts and returns audios and texts. Pick a provider, add as many inputs
as it needs, press **Process**. What comes back is shown in order: a player for each audio, a box for each text.

Adding an API takes an entry in `config.yaml` and a small Python class. The page itself stays the same.

## Run

You need Python 3.10 or newer.

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python servers/dummy_server.py   # in another terminal: a stand-in API for the dummy providers
.venv/bin/python demo.py                   # http://127.0.0.1:7860
```

| Option | Meaning |
|---|---|
| `--config` | another provider config file |
| `--host` | address to listen on; `0.0.0.0` lets other machines connect |
| `--port` | default: the first free one from 7860 |
| `--share` | also create a public link |

Browsers only allow the microphone on `localhost` or https.

## Add a provider

**1. Describe it in `config.yaml`.** The first one is selected when the page opens.

```yaml
providers:
  - name: my-extractor                              # shown in the list; must be unique
    api: https://example.com/extract
    parser: providers.my_api.Extractor              # the class from step 2
    usage: "1. mixture, 2. reference"               # optional: shown above the inputs
    default_queries: "format=wav"                   # optional: prefills "queries"
    default_params: {threshold: 0.5}                # optional: prefills "parameters"
```

"queries" go into the URL, "parameters" are sent as form fields, and the token, if any, as `Authorization: Bearer ...`.

**2. Write the parser**, here in `providers/my_api.py`. It sends the request and returns what to show. In both directions,
a `Path` is an audio file and a `str` is text.

```python
from .providers import Provider


class Extractor(Provider):
    def __call__(self, inputs, queries, params):
        mixture, reference = self.expect(inputs, "audio", "audio")
        response = self.post(queries, params, files=[("mixture", mixture), ("reference", reference)])
        return {"Extracted voice": self.save_audio(response.content)}
```

It can return:

| Return value | Shown as |
|---|---|
| `item` | one output |
| `[item, item, ...]` | that many outputs, in that order, named "Output 1", "Output 2", ... |
| `{"Label": item, ...}` | the same, with your labels |

For an error the user should see, raise `ValueError("...")`.

`Provider` has helpers for the usual steps:

| Helper | What it does |
|---|---|
| `expect(inputs, "audio", "text")` | returns the inputs, or tells the user which kinds are needed |
| `post(queries, params, files, extra_fields)` | sends the form, with any number of files; an HTTP error becomes a message |
| `json_object(response)` | reads a JSON reply |
| `save_audio(content, suffix)` | turns audio bytes into a `Path` to return |

[`providers/dummy.py`](providers/dummy.py) has four working examples.

## Files

| Path | What it is |
|---|---|
| `demo.py` | the page |
| `config.yaml` | the providers |
| `providers/providers.py` | the base class of the parsers |
| `providers/dummy.py` | the parsers for the dummy server |
| `servers/dummy_server.py` | the stand-in API |
