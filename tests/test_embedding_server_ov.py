"""The OpenVINO (NPU) embedding server speaks the OpenAI `/v1/embeddings` shape that his_ai.knowledge.semantic uses."""

from __future__ import annotations

import json
import sys
import threading
from http.server import ThreadingHTTPServer
from pathlib import Path

import httpx
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import embedding_server_ov as server

from his_ai.knowledge.semantic import HttpEmbedder


def test_validates_input_like_the_openai_api():
    assert server.parse_request(json.dumps({"model": "bge-m3-ov", "input": "hello"}).encode()) == ["hello"]
    assert server.parse_request(json.dumps({"input": ["a", "b"]}).encode()) == ["a", "b"]
    for bad in (b"not json", b"{}", json.dumps({"input": []}).encode(), json.dumps({"input": [1]}).encode(),
                json.dumps({"input": ["x"] * (server.MAX_INPUTS + 1)}).encode(),
                json.dumps({"input": ["x" * (server.MAX_CHARS + 1)]}).encode()):
        with pytest.raises(ValueError):
            server.parse_request(bad)


class FakeModel:
    def __init__(self, fail: bool = False) -> None:
        self.fail = fail
        self.calls = 0

    def embed_batch(self, texts: list[str]) -> list[list[float]]:
        self.calls += 1
        if self.fail:
            raise RuntimeError("ZE_RESULT_ERROR_DEVICE_LOST")
        return [[float(len(text)), 1.0] for text in texts]


def test_long_texts_use_a_cpu_copy_loaded_only_for_that_batch():
    """A second NPU shape cost 1.1 GB, and loading one at run time beside the speech servers failed on the NPU
    ("driver is not initialized"), so texts over 128 tokens (guide texts, embedded once and cached) use the CPU."""
    loads: list[str] = []
    runs: list[tuple[str, int, int]] = []
    model = server.OpenVinoBgeM3.__new__(server.OpenVinoBgeM3)
    model._load_cpu = lambda: loads.append("cpu") or "cpu"
    model._resident = "npu"
    model._tokenize = lambda text: [0] + [5] * {"long": 300, "huge": 900}.get(text, 3) + [2]
    model._infer = lambda compiled, ids, size: runs.append((compiled, len(ids), size)) or [1.0]
    assert model.embed_batch(["short"]) == [[1.0]] and loads == [] and runs == [("npu", 5, 128)]
    assert model.embed_batch(["short", "long", "huge"]) == [[1.0]] * 3
    assert loads == ["cpu"]  # loaded once for the batch
    assert runs[1:] == [("npu", 5, 128), ("cpu", 302, 302), ("cpu", 902, 512)]  # no padding on the CPU; cut at 512
    model.embed_batch(["long"])
    assert loads == ["cpu", "cpu"]  # released after each batch, so it is loaded again


def test_npu_failure_falls_back_to_cpu():
    npu, cpu = FakeModel(fail=True), FakeModel()
    engine = server.Engine("NPU", factory=lambda device: npu if device == "NPU" else cpu)
    assert engine.embed(["abc"]) == [[3.0, 1.0]]
    assert engine.device == "CPU" and engine.embed(["ab"]) == [[2.0, 1.0]]


def test_the_ai_service_client_reads_the_server_reply():
    engine = server.Engine("CPU", factory=lambda device: FakeModel())
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.make_handler(engine, "bge-m3-ov"))
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    try:
        url = f"http://127.0.0.1:{httpd.server_address[1]}"
        assert HttpEmbedder(url, "bge-m3-ov")(["vendor", "GSTIN no"]) == [[6.0, 1.0], [8.0, 1.0]]
        health = httpx.get(url + "/health").json()
        assert health == {"status": "ok", "model": "bge-m3-ov", "device": "CPU"}
        assert httpx.post(url + "/v1/embeddings", content=b"{}").status_code == 400
    finally:
        httpd.shutdown()


def test_server_refuses_non_loopback_hosts():
    with pytest.raises(SystemExit):
        server.main(["--model", "x", "--host", "0.0.0.0"])
