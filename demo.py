"""General Gradio demo for audio-to-audio, text-to-audio and audio-to-text APIs.

Run::

    .venv/bin/python demo.py            # http://127.0.0.1:7860

Providers come from config.yaml (see the comments there). Each tab lists the
providers whose ``task`` matches it. Picking a provider prefills "queries" (a
URL query string) and "parameters" (a JSON object sent as form fields) with its
defaults; the provider's parser class sends the request and returns the bare
text or audio. See providers/providers.py for the parser interface.
"""

import argparse
import importlib
import json
import os
from pathlib import Path

import gradio as gr
import requests
import yaml

ROOT = Path(__file__).resolve().parent
# task -> (input modality, output modality)
TASKS = {
    "audio-to-audio": ("audio", "audio"),
    "text-to-audio": ("text", "audio"),
    "audio-to-text": ("audio", "text"),
}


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
        for key in ("name", "task", "api", "parser"):
            if not isinstance(provider.get(key), str) or not provider[key].strip():
                raise SystemExit(f"{where} needs a non-empty string '{key}'.")
        if provider["task"] not in TASKS:
            raise SystemExit(f"{where}: task must be one of {', '.join(TASKS)}.")
        if (provider["task"], provider["name"]) in seen:
            raise SystemExit(f"{where}: duplicate name '{provider['name']}' for {provider['task']}.")
        seen.add((provider["task"], provider["name"]))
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


def modality(kind: str, label: str, interactive: bool):
    if kind == "text":
        return gr.Textbox(label=label, lines=6, interactive=interactive)
    if interactive:
        return gr.Audio(label=label, type="filepath", sources=["upload", "microphone"])
    return gr.Audio(label=label, type="filepath", interactive=False)


def build_tab(task: str, providers: list[dict]) -> None:
    source_kind, target_kind = TASKS[task]
    if not providers:
        gr.Markdown(f"No provider with `task: {task}` in the config.")
        return
    by_name = {provider["name"]: provider for provider in providers}
    first = providers[0]

    with gr.Row():
        provider = gr.Dropdown(
            label="provider", choices=list(by_name), value=first["name"],
            interactive=True, allow_custom_value=False, scale=1,
        )
        token = gr.Textbox(label="token", type="password", placeholder="Optional API token", scale=2)
    queries = gr.Textbox(label="queries", value=default_queries(first), placeholder="key=value&other=value")
    params = gr.Textbox(label="parameters", value=default_params(first), placeholder='{"key": "value"}')
    with gr.Row():
        source = modality(source_kind, f"{source_kind.capitalize()} input", interactive=True)
    button = gr.Button("Process", variant="primary")
    with gr.Row():
        target = modality(target_kind, f"{target_kind.capitalize()} output", interactive=False)

    def select_provider(name: str):
        return default_queries(by_name[name]), default_params(by_name[name])

    def process(name: str, token: str, queries: str, params: str, value: str | None):
        try:
            if name not in by_name:
                raise ValueError(f"Unknown provider: {name}.")
            if not value or not value.strip():
                raise ValueError(f"Provide {source_kind} input before clicking Process.")
            if source_kind == "audio" and not Path(value).is_file():
                raise ValueError("The audio input file is missing; upload it again.")
            chosen = by_name[name]
            parser = chosen["parser_class"](api=chosen["api"], token=token or "")
            return parser(value, queries.strip(), parse_params(params))
        except (ValueError, OSError, requests.RequestException) as exc:
            raise gr.Error(str(exc)) from exc

    provider.change(select_provider, inputs=[provider], outputs=[queries, params], queue=False)
    button.click(
        process, inputs=[provider, token, queries, params, source], outputs=target,
        api_name=task.replace("-", "_"),
    )


def build_demo(config: dict) -> gr.Blocks:
    with gr.Blocks(title="Audio / text API demo") as demo:
        for task in TASKS:
            with gr.Tab(task):
                build_tab(task, [p for p in config["providers"] if p["task"] == task])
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
