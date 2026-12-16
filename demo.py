"""General Gradio demo for APIs that take and return any number of audios and texts.

Run::

    .venv/bin/python demo.py            # http://127.0.0.1:7860

Providers come from config.yaml (see the comments there). Picking one prefills
"queries" (a URL query string) and "parameters" (a JSON object sent as form
fields) with its defaults. The inputs start empty and are added one by one; the
provider's parser class sends them and returns what to show, in order. See
providers/providers.py for the parser interface.
"""

import argparse
import importlib
import json
import os
import uuid
from functools import partial
from pathlib import Path

import gradio as gr
import requests
import yaml

from providers.providers import Item, kind

ROOT = Path(__file__).resolve().parent


def load_config(path: Path) -> dict:
    config = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    providers = config.get("providers")
    if not isinstance(providers, list) or not providers:
        raise SystemExit(f"{path}: 'providers' must be a non-empty list.")
    seen = set()
    for index, provider in enumerate(providers, 1):
        where = f"{path}: provider #{index}"
        if not isinstance(provider, dict):
            raise SystemExit(f"{where} must be a mapping.")
        for key in ("name", "api", "parser"):
            if not isinstance(provider.get(key), str) or not provider[key].strip():
                raise SystemExit(f"{where} needs a non-empty string '{key}'.")
        if provider["name"] in seen:
            raise SystemExit(f"{where}: duplicate name '{provider['name']}'.")
        seen.add(provider["name"])
        if not isinstance(provider.get("default_params") or {}, dict):
            raise SystemExit(f"{where}: default_params must be a mapping.")
        provider["parser_class"] = load_parser(provider["parser"], where)
    return config


def load_parser(dotted: str, where: str) -> type:
    module_name, _, class_name = dotted.rpartition(".")
    try:
        parser = getattr(importlib.import_module(module_name), class_name)
    except (ImportError, AttributeError, ValueError) as exc:
        raise SystemExit(f"{where}: cannot import parser '{dotted}': {exc}") from exc
    if not callable(parser):
        raise SystemExit(f"{where}: parser '{dotted}' is not a class.")
    return parser


def default_queries(provider: dict) -> str:
    return str(provider.get("default_queries") or "")


def usage(provider: dict) -> str:
    text = str(provider.get("usage") or "")
    return f"**Inputs:** {text}" if text else ""


def default_params(provider: dict) -> str:
    params = provider.get("default_params") or {}
    return json.dumps(params, ensure_ascii=False) if params else ""


def parse_params(text: str) -> dict:
    try:
        params = json.loads(text.strip() or "{}")
    except json.JSONDecodeError as exc:
        raise ValueError(f"Parameters must be a JSON object: {exc.msg}.") from exc
    if not isinstance(params, dict):
        raise ValueError("Parameters must be a JSON object.")
    return params


def labelled(returned: Item | list[Item] | dict[str, Item]) -> list[tuple[str, Item]]:
    """What a parser returned, as (label, item) pairs."""
    if isinstance(returned, dict):
        pairs = [(str(label), item) for label, item in returned.items()]
    else:
        items = returned if isinstance(returned, (list, tuple)) else [returned]
        pairs = [(f"Output {i}", item) for i, item in enumerate(items, 1)]
    for label, item in pairs:
        if not isinstance(item, Item):
            raise ValueError(f"{label}: a parser must return Path (audio) or str (text), not {type(item).__name__}.")
    return pairs


def build_demo(config: dict) -> gr.Blocks:
    by_name = {provider["name"]: provider for provider in config["providers"]}
    first = config["providers"][0]

    def select_provider(name: str):
        return usage(by_name[name]), default_queries(by_name[name]), default_params(by_name[name])

    def process(kinds: list[str], name: str, token: str, queries: str, params: str, *values: str | None):
        yield []  # the last results must not stay next to an error
        try:
            inputs = []
            for i, (input_kind, value) in enumerate(zip(kinds, values), 1):
                if not value or not value.strip():
                    raise ValueError(f"Input {i} is empty.")
                inputs.append(Path(value) if input_kind == "audio" else value)
            chosen = by_name[name]
            parser = chosen["parser_class"](api=chosen["api"], token=token or "")
            yield labelled(parser(inputs, queries.strip(), parse_params(params)))
        except (ValueError, OSError, requests.RequestException) as exc:
            raise gr.Error(str(exc)) from exc

    with gr.Blocks(title="Audio / text API demo") as demo:
        fields = gr.State([])  # (id, kind) of every input
        results = gr.State([])  # (label, item) of every output

        with gr.Row():
            provider = gr.Dropdown(
                label="provider", choices=list(by_name), value=first["name"],
                interactive=True, allow_custom_value=False, scale=1,
            )
            token = gr.Textbox(label="token", type="password", placeholder="Optional API token", scale=2)
        queries = gr.Textbox(label="queries", value=default_queries(first), placeholder="key=value&other=value")
        params = gr.Textbox(label="parameters", value=default_params(first), placeholder='{"key": "value"}')
        needs = gr.Markdown(usage(first))
        provider.change(select_provider, provider, [needs, queries, params], queue=False)

        with gr.Row():
            # a new id each time, so that an input added after a removal starts empty
            gr.Button("Add audio").click(lambda f: [*f, (uuid.uuid4().hex, "audio")], fields, fields)
            gr.Button("Add text").click(lambda f: [*f, (uuid.uuid4().hex, "text")], fields, fields)
            gr.Button("Remove last").click(lambda f: f[:-1], fields, fields)

        @gr.render(inputs=fields)
        def show_inputs(current: list[tuple[str, str]]):
            if not current:
                return
            boxes = []
            # In a column of their own: otherwise the next input takes the place of the button, and the page gives it
            # the button's value, "Process". The keys keep what was entered when others are added.
            with gr.Column(key="inputs"):
                for i, (key, input_kind) in enumerate(current, 1):
                    if input_kind == "audio":
                        boxes.append(gr.Audio(
                            label=f"{i}. audio", type="filepath", sources=["upload", "microphone"], key=key,
                        ))
                    else:
                        boxes.append(gr.Textbox(label=f"{i}. text", lines=3, key=key))
            kinds = [input_kind for _, input_kind in current]
            gr.Button("Process", variant="primary", key="process").click(
                partial(process, kinds), [provider, token, queries, params, *boxes], results,
            )

        @gr.render(inputs=results)
        def show_results(pairs: list[tuple[str, Item]]):
            for label, item in pairs:
                if kind(item) == "audio":
                    gr.Audio(item, label=label, interactive=False)
                else:
                    gr.Textbox(item, label=label, lines=3, interactive=False)

    return demo.queue()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--config", type=Path, default=ROOT / "config.yaml", help="Provider config file")
    parser.add_argument("--host", default="127.0.0.1", help="Gradio bind address (default: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=None, help="Gradio port (default: first free from 7860)")
    parser.add_argument("--share", action="store_true", help="Create a public Gradio share link")
    args = parser.parse_args()

    # The default /tmp/gradio may belong to another user on a shared machine.
    os.environ.setdefault("GRADIO_TEMP_DIR", str(ROOT / ".temp" / "gradio"))
    config = load_config(args.config)
    build_demo(config).launch(server_name=args.host, server_port=args.port, share=args.share)


if __name__ == "__main__":
    main()
