"""Local Hindi <-> English translation server for HIS AI (owner decision 2026-12-10).

Runs AI4Bharat IndicTrans2 distilled 200M (MIT) in both directions on CPU, in its own venv
(`%LOCALAPPDATA%\\HIS_AI\\translate\\.venv`; torch, transformers<5, sentencepiece, sacremoses, indic-nlp-library).
Started by `scripts/Start-TranslationModel.ps1`. Binds to loopback only, never logs or stores text.

The official IndicTransToolkit has no Windows wheel (it needs a C++ compiler), so the same pre/post-processing is done
here with its pure-Python building blocks: punctuation normalisation, Moses tokenising for English, Indic normalising
and tokenising for Hindi, the "src tgt" language tags, and detokenising. HIS values are protected by the caller
(`his_ai/translation.py`), so the toolkit's own placeholder step is not needed.

API: POST /translate {"text": [...], "src": "hin_Deva"|"eng_Latn", "tgt": ...} -> {"text": [...]}; GET /health.
"""

import argparse
import json
import os
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import torch
from indicnlp.normalize.indic_normalize import IndicNormalizerFactory
from indicnlp.tokenize import indic_detokenize, indic_tokenize
from sacremoses import MosesDetokenizer, MosesPunctNormalizer, MosesTokenizer
from transformers import AutoModelForSeq2SeqLM, AutoTokenizer

HINDI, ENGLISH = "hin_Deva", "eng_Latn"
DIRECTIONS = {(HINDI, ENGLISH): "indic-en", (ENGLISH, HINDI): "en-indic"}
LOOPBACK = frozenset({"127.0.0.1", "::1", "localhost"})
MAX_ITEMS = 16
MAX_CHARS = 2000
MAX_BODY = 64 * 1024
MAX_NEW_TOKENS = 256


class Processor:
    def __init__(self) -> None:
        self.punct = MosesPunctNormalizer(lang="en")
        self.en_tok = MosesTokenizer(lang="en")
        self.en_detok = MosesDetokenizer(lang="en")
        self.hi_norm = IndicNormalizerFactory().get_normalizer("hi")

    def pre(self, text: str, src: str, tgt: str) -> str:
        text = self.punct.normalize(text.strip())
        if src == ENGLISH:
            tokens = self.en_tok.tokenize(text, escape=False)
        else:
            tokens = indic_tokenize.trivial_tokenize(self.hi_norm.normalize(text), "hi")
        return f"{src} {tgt} " + " ".join(tokens).replace(" ् ", "्")

    def post(self, text: str, tgt: str) -> str:
        if tgt == ENGLISH:
            return self.en_detok.detokenize(text.split())
        return indic_detokenize.trivial_detokenize(text.replace(" ् ", "्"), "hi")


class Translator:
    def __init__(self, model_root: str, threads: int, beams: int, quantize: bool) -> None:
        torch.set_num_threads(threads)
        self.beams = beams
        self.processor = Processor()
        self.lock = threading.Lock()  # one batch at a time: the CPU is shared with the chat and speech models
        self.models = {}
        for name in DIRECTIONS.values():
            path = os.path.join(model_root, name)
            tokenizer = AutoTokenizer.from_pretrained(path, trust_remote_code=True)
            model = AutoModelForSeq2SeqLM.from_pretrained(path, trust_remote_code=True).eval()
            if quantize:
                model = torch.ao.quantization.quantize_dynamic(model, {torch.nn.Linear}, dtype=torch.qint8)
            self.models[name] = (tokenizer, model)

    def translate(self, texts: list[str], src: str, tgt: str) -> list[str]:
        tokenizer, model = self.models[DIRECTIONS[(src, tgt)]]
        batch = [self.processor.pre(t, src, tgt) for t in texts]
        with self.lock, torch.inference_mode():
            tokenizer._switch_to_input_mode()
            inputs = tokenizer(batch, truncation=True, padding="longest", return_tensors="pt",
                               return_attention_mask=True)
            output = model.generate(**inputs, use_cache=True, min_length=0, max_new_tokens=MAX_NEW_TOKENS,
                                    num_beams=self.beams, num_return_sequences=1)
            tokenizer._switch_to_target_mode()
            try:
                decoded = tokenizer.batch_decode(output.tolist(), skip_special_tokens=True,
                                                 clean_up_tokenization_spaces=True)
            finally:
                tokenizer._switch_to_input_mode()
        return [self.processor.post(t, tgt) for t in decoded]


def validate(body: object) -> tuple[list[str], str, str]:
    if not isinstance(body, dict):
        raise TypeError("body must be an object")
    texts, src, tgt = body.get("text"), body.get("src"), body.get("tgt")
    if (src, tgt) not in DIRECTIONS:
        raise ValueError("unsupported language pair")
    if not isinstance(texts, list) or not 1 <= len(texts) <= MAX_ITEMS:
        raise ValueError(f"text must be a list of 1-{MAX_ITEMS} strings")
    if not all(isinstance(t, str) and 0 < len(t) <= MAX_CHARS for t in texts):
        raise ValueError(f"each text must be 1-{MAX_CHARS} characters")
    return texts, src, tgt


def make_handler(translator: Translator) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: object) -> None:  # never log requests: they hold patient text
            return

        def reply(self, status: int, data: dict) -> None:
            payload = json.dumps(data, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(payload)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(payload)

        def do_GET(self) -> None:
            if self.path == "/health":
                self.reply(200, {"status": "ok"})
            else:
                self.reply(404, {"error": "not found"})

        def do_POST(self) -> None:
            if self.path != "/translate":
                self.reply(404, {"error": "not found"})
                return
            length = int(self.headers.get("Content-Length") or 0)
            if not 0 < length <= MAX_BODY:
                self.reply(413, {"error": "body too large"})
                return
            try:
                texts, src, tgt = validate(json.loads(self.rfile.read(length)))
            except (ValueError, TypeError, UnicodeDecodeError) as exc:
                self.reply(400, {"error": str(exc)})
                return
            try:
                self.reply(200, {"text": translator.translate(texts, src, tgt)})
            except Exception:  # noqa: BLE001 - report failure without echoing text
                self.reply(500, {"error": "translation failed"})

    return Handler


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--model-root", required=True)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=18084)
    parser.add_argument("--threads", type=int, default=4)
    parser.add_argument("--beams", type=int, default=2)
    parser.add_argument("--quantize", action="store_true", help="int8 dynamic quantisation of linear layers")
    parser.add_argument("--benchmark", action="store_true", help="time sample sentences and exit")
    args = parser.parse_args()
    if args.host not in LOOPBACK:
        sys.exit("The translation server must bind to loopback: chat text may hold patient data.")
    started = time.perf_counter()
    translator = Translator(args.model_root, args.threads, args.beams, args.quantize)
    print(f"Models loaded in {time.perf_counter() - started:.1f}s", flush=True)
    if args.benchmark:
        benchmark(translator)
        return
    server = ThreadingHTTPServer((args.host, args.port), make_handler(translator))
    print(f"Translation server listening on http://{args.host}:{args.port}", flush=True)
    server.serve_forever()


def benchmark(translator: Translator) -> None:
    samples = [
        ([ "सभी वेंडर के नाम दिखाओ"], HINDI, ENGLISH),
        (["[1] का संपर्क नंबर बदलकर [2] कर दो"], HINDI, ENGLISH),
        (["Here are the vendors you can see."], ENGLISH, HINDI),
        (["Vendor [1] has GSTIN [2] and [3] credit days.", "Please review the details and confirm the change.",
          "I have prepared the change for approval; nothing is saved until you confirm it.",
          "You can open [4] to edit this vendor."], ENGLISH, HINDI),
    ]
    for texts, src, tgt in samples:
        translator.translate(texts, src, tgt)  # warm up
        started = time.perf_counter()
        out = translator.translate(texts, src, tgt)
        elapsed = time.perf_counter() - started
        print(f"{src}->{tgt} {sum(map(len, texts))} chars {elapsed:.2f}s")
        for line in out:
            print("   ", line.encode("unicode_escape").decode("ascii") if os.environ.get("ASCII_OUT") else line)


if __name__ == "__main__":
    main()
