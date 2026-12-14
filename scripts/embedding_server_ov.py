"""BGE-M3 embeddings on the Intel NPU (OpenVINO) with the OpenAI-compatible `POST /v1/embeddings` API.

Started by `scripts/Start-EmbeddingModel.ps1` (engine auto/npu). The owner chose NPU offload (2026-12-10) so the Arc
GPU stays free for the chat model. Measured on this laptop's Intel AI Boost: 0.045-0.08 s per question (128-token
shape); vectors match the llama.cpp BGE-M3 server at cosine 0.998-0.999. It reports its model as `bge-m3-ov`, so the
AI service caches its vectors apart from the llama.cpp ones.

The NPU needs fixed input sizes: questions are padded to 128 tokens; longer texts run on the CPU (see OpenVinoBgeM3).
The compiled NPU shape is cached on disk (`--cache-dir`), so only the first start takes minutes. If the NPU fails, the
server switches to the CPU for the rest of its run.
Binds to loopback only and never logs text. Needs the OpenVINO venv; the module imports without it for tests.
"""

from __future__ import annotations

import argparse
import json
import sys
import threading
from collections.abc import Callable
from http.server import ThreadingHTTPServer
from pathlib import Path
from typing import Any, Protocol

# Started with `python -I` (no script folder on sys.path), so the shared helper next to this file is added here.
sys.path.insert(0, str(Path(__file__).resolve().parent))
from local_http import JsonHandler, require_loopback

BUCKETS = (128, 512)  # token lengths compiled for the NPU; BGE-M3 is used with a 512-token window here
MAX_INPUTS = 64
MAX_CHARS = 8000
MAX_BODY = 4 * 1024 * 1024
PAD_ID = 1  # XLM-RoBERTa <pad>


class Model(Protocol):
    def embed_batch(self, texts: list[str]) -> list[list[float]]: ...


def parse_request(body: bytes) -> list[str]:
    """The `input` texts of an OpenAI embeddings request (a string or a list of strings)."""
    try:
        data = json.loads(body)
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise ValueError("body must be JSON") from exc
    texts = data.get("input") if isinstance(data, dict) else None
    if isinstance(texts, str):
        texts = [texts]
    if not isinstance(texts, list) or not 1 <= len(texts) <= MAX_INPUTS:
        raise ValueError(f"input must be a string or a list of 1-{MAX_INPUTS} strings")
    if not all(isinstance(t, str) and len(t) <= MAX_CHARS for t in texts):
        raise ValueError(f"each input must be a string of at most {MAX_CHARS} characters")
    return texts


class OpenVinoBgeM3:
    """BGE-M3 dense vectors (CLS pooling, the model's `sentence_embedding` output).

    Questions run on ``device`` (the NPU) in a 128-token shape loaded at start. Longer texts (guide texts up to 512
    tokens, embedded once and then cached by the AI service) run on a CPU copy loaded for that batch and released
    afterwards: each NPU shape holds ~1.1 GB (both shapes kept: 2.8 GB), and loading a second NPU shape at run time
    beside the NPU speech servers failed with "driver is not initialized" (11 Dec 2026), so nothing is loaded onto the
    NPU after start.
    """

    def __init__(self, model: str, device: str, cache_dir: str | None) -> None:
        import numpy as np
        import openvino as ov
        import openvino_tokenizers  # noqa: F401 - registers the tokenizer operations

        self._np = np
        self._core = ov.Core()
        if cache_dir:
            self._core.set_property({"CACHE_DIR": cache_dir})
        self._xml = f"{model.rstrip('/\\')}/openvino_model.xml"
        self._tokenizer = self._core.compile_model(self._xml.replace("openvino_model", "openvino_tokenizer"), "CPU")
        graph = self._core.read_model(self._xml)
        graph.reshape({"input_ids": [1, BUCKETS[0]], "attention_mask": [1, BUCKETS[0]]})
        self._resident = self._core.compile_model(graph, device)

    def _load_cpu(self) -> Any:
        return self._core.compile_model(self._xml, "CPU")  # dynamic shapes: no padding needed on the CPU

    def _tokenize(self, text: str) -> list[int]:
        encoded = self._tokenizer([text])
        return [int(i) for i in encoded["input_ids"][0][encoded["attention_mask"][0] > 0]]

    def _infer(self, compiled: Any, ids: list[int], size: int) -> list[float]:
        np = self._np
        if len(ids) > size:
            ids = ids[: size - 1] + ids[-1:]  # keep the closing </s>
        input_ids = np.full((1, size), PAD_ID, dtype=np.int64)
        mask = np.zeros((1, size), dtype=np.int64)
        input_ids[0, : len(ids)] = ids
        mask[0, : len(ids)] = 1
        vector = compiled({"input_ids": input_ids, "attention_mask": mask})["sentence_embedding"][0]
        norm = float(np.linalg.norm(vector))
        return [float(v) / norm for v in vector] if norm else [float(v) for v in vector]

    def embed_batch(self, texts: list[str]) -> list[list[float]]:
        short, longest = BUCKETS[0], BUCKETS[-1]
        token_lists = [self._tokenize(text) for text in texts]
        cpu = self._load_cpu() if any(len(ids) > short for ids in token_lists) else None
        try:
            return [self._infer(self._resident, ids, short) if len(ids) <= short
                    else self._infer(cpu, ids, min(len(ids), longest)) for ids in token_lists]
        finally:
            del cpu  # frees the CPU copy until the next batch with long texts


class Engine:
    """One text at a time on the chosen device; on a device error, moves to the CPU for good and retries."""

    def __init__(self, device: str, factory: Callable[[str], Model]) -> None:
        self._factory = factory
        self.device = device
        self._model = factory(device)
        self._lock = threading.Lock()

    def embed(self, texts: list[str]) -> list[list[float]]:
        with self._lock:
            try:
                return self._model.embed_batch(texts)
            except RuntimeError:
                if self.device == "CPU":
                    raise
                print(f"Embeddings on {self.device} failed; continuing on the CPU.", file=sys.stderr, flush=True)
                self.device = "CPU"
                self._model = self._factory("CPU")
                return self._model.embed_batch(texts)


def make_handler(engine: Engine, model_name: str) -> type[JsonHandler]:
    class Handler(JsonHandler):
        def do_GET(self) -> None:
            if self.path == "/health":
                self.reply(200, {"status": "ok", "model": model_name, "device": engine.device})
            else:
                self.reply(404, {"error": "not found"})

        def do_POST(self) -> None:
            if self.path not in ("/v1/embeddings", "/embeddings"):
                self.reply(404, {"error": "not found"})
                return
            body = self.body(MAX_BODY)
            if body is None:
                return
            try:
                texts = parse_request(body)
            except ValueError as exc:
                self.reply(400, {"error": str(exc)})
                return
            try:
                vectors = engine.embed(texts)
            except Exception:  # noqa: BLE001 - report failure without echoing text
                self.reply(500, {"error": "embedding failed"})
                return
            data: list[dict[str, Any]] = [{"object": "embedding", "index": i, "embedding": v}
                                          for i, v in enumerate(vectors)]
            self.reply(200, {"object": "list", "model": model_name, "data": data})

    return Handler


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--model", required=True, help="OpenVINO BGE-M3 folder (openvino_model.xml, tokenizer)")
    parser.add_argument("--device", default="NPU", choices=("NPU", "CPU", "GPU"))
    parser.add_argument("--name", default="bge-m3-ov", help="model name reported to clients")
    parser.add_argument("--cache-dir", default=None, help="OpenVINO compiled-model cache")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=18081)
    args = parser.parse_args(argv)
    require_loopback(args.host, "embedding")
    engine = Engine(args.device, lambda device: OpenVinoBgeM3(args.model, device, args.cache_dir))
    server = ThreadingHTTPServer((args.host, args.port), make_handler(engine, args.name))
    print(f"Embedding server ({args.name}, {engine.device}) listening on http://{args.host}:{args.port}", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
