"""LoRA fine-tuning of a Qwen3 model for the HIS AI agent on an Intel Arc GPU (PyTorch XPU), CPU as fallback.

Runs in the separate fine-tuning environment (scripts/finetune/Setup-FinetuneEnv.ps1), never in the app's venv.

Data: JSONL from make_vendor_dataset.py, one conversation per line: {"messages": [...], "tools": [...]} in the
exact shape the agent sends the model (system prompt, untrusted context, native tool calls, tool results).
Only the assistant turns are learned; the prompt, context and tool results are masked out of the loss.

  python train_lora_xpu.py --base <hf model dir> --data train.jsonl --out <adapter dir>
  python train_lora_xpu.py --base <hf model dir> --benchmark 2048,5600      # seconds per step, peak memory

A run saves the adapter, optimizer and step every --save-steps, so a crash or reboot resumes with --resume.
"""

from __future__ import annotations

import argparse
import json
import math
import random
import time
from pathlib import Path
from typing import Any

import torch
from peft import LoraConfig, PeftModel, get_peft_model
from transformers import AutoModelForCausalLM, AutoTokenizer

ASSISTANT_START = "<|im_start|>assistant\n"
TURN_END = "<|im_end|>"
LORA_TARGETS = ["q_proj", "k_proj", "v_proj", "o_proj", "gate_proj", "up_proj", "down_proj"]
IGNORE = -100


def device() -> torch.device:
    return torch.device("xpu") if hasattr(torch, "xpu") and torch.xpu.is_available() else torch.device("cpu")


def encode(tokenizer: Any, example: dict[str, Any], max_len: int) -> dict[str, list[int]] | None:
    """Token ids and labels where only assistant turns (and their end marker) count. None when too long."""
    text = tokenizer.apply_chat_template(example["messages"], tools=example.get("tools") or None, tokenize=False,
                                         enable_thinking=False)
    enc = tokenizer(text, return_offsets_mapping=True, add_special_tokens=False)
    if len(enc["input_ids"]) > max_len:
        return None
    spans: list[tuple[int, int]] = []
    start = text.find(ASSISTANT_START)
    while start != -1:
        begin = start + len(ASSISTANT_START)
        end = text.find(TURN_END, begin)
        end = len(text) if end == -1 else end + len(TURN_END)
        spans.append((begin, end))
        start = text.find(ASSISTANT_START, end)
    labels = [tok if any(b <= s < e for b, e in spans) else IGNORE
              for tok, (s, _) in zip(enc["input_ids"], enc["offset_mapping"], strict=True)]
    if all(label == IGNORE for label in labels):
        return None
    return {"input_ids": enc["input_ids"], "labels": labels}


def _register_xpu_attention() -> str:
    """Attention that fits long prompts on an Intel Arc GPU.

    PyTorch XPU's memory-efficient SDPA kernel trains fine, but only when keys/values are not grouped (GQA).
    Qwen3 uses GQA, so Transformers' default SDPA fell back to the math kernel, which builds the full fp32 attention
    matrix: 1 GiB per layer at 4,096 tokens, and the 7.9 GB GPU ran out. Here keys/values are expanded first and the
    efficient kernel is required (math only as a fallback), so a 6,000-token admin prompt fits.
    """
    from torch.nn.attention import SDPBackend, sdpa_kernel
    from transformers import AttentionInterface
    from transformers.integrations import sdpa_attention

    def xpu_efficient(module: Any, query: torch.Tensor, key: torch.Tensor, value: torch.Tensor, *args: Any,
                      **kwargs: Any) -> Any:
        original = sdpa_attention.use_gqa_in_sdpa
        sdpa_attention.use_gqa_in_sdpa = lambda *a, **k: False
        try:
            with sdpa_kernel([SDPBackend.EFFICIENT_ATTENTION, SDPBackend.MATH]):
                return sdpa_attention.sdpa_attention_forward(module, query, key, value, *args, **kwargs)
        finally:
            sdpa_attention.use_gqa_in_sdpa = original

    AttentionInterface.register("xpu_efficient", xpu_efficient)
    return "xpu_efficient"


def load_model(base: str, rank: int, resume: Path | None, dev: torch.device) -> Any:
    attention = _register_xpu_attention() if dev.type == "xpu" else "sdpa"
    model = AutoModelForCausalLM.from_pretrained(base, dtype=torch.bfloat16, attn_implementation=attention)
    model.gradient_checkpointing_enable(gradient_checkpointing_kwargs={"use_reentrant": False})
    model.enable_input_require_grads()
    model.config.use_cache = False
    if resume is not None and (resume / "adapter_config.json").exists():
        model = PeftModel.from_pretrained(model, resume, is_trainable=True)
    else:
        model = get_peft_model(model, LoraConfig(r=rank, lora_alpha=rank * 2, lora_dropout=0.05,
                                                 target_modules=LORA_TARGETS, task_type="CAUSAL_LM"))
    # Transformers applies gradient checkpointing only in training mode; without it a 1,024-token step ran out of
    # memory. from_pretrained returns the layers in eval mode.
    model.train()
    return model.to(dev)


def step_loss(model: Any, item: dict[str, list[int]], dev: torch.device) -> torch.Tensor:
    """Cross-entropy on the assistant tokens only, projecting just those positions onto the vocabulary.

    The usual ``model(labels=...)`` builds logits for every position: with Qwen's 151k vocabulary that is about
    1.2 GB per 2,000 tokens (plus its gradient) and ran out of the Arc GPU's 7.9 GB. The prompt and tool results
    are masked anyway, so only the few hundred learned positions are projected. Same loss, a fraction of the memory.

    The positions are picked with ``index_select`` from a list built in Python: boolean-mask indexing on the XPU
    crashed the Intel driver (AssertHandler, exit 139) on 2026-12-10.
    """
    ids = torch.tensor([item["input_ids"]], device=dev)
    # Position i predicts token i + 1.
    positions = [i for i, label in enumerate(item["labels"][1:]) if label != IGNORE]
    index = torch.tensor(positions, device=dev)
    targets = torch.tensor([item["labels"][i + 1] for i in positions], device=dev)
    causal_lm = model.get_base_model()
    with torch.autocast(device_type=dev.type, dtype=torch.bfloat16):
        hidden = causal_lm.model(input_ids=ids).last_hidden_state[0]
        logits = causal_lm.lm_head(hidden.index_select(0, index)).float()
    return torch.nn.functional.cross_entropy(logits, targets)


def benchmark(args: argparse.Namespace) -> None:
    dev = device()
    model = load_model(args.base, args.rank, None, dev)
    optim = torch.optim.AdamW([p for p in model.parameters() if p.requires_grad], lr=args.lr)
    for length in (int(n) for n in args.benchmark.split(",")):
        # A real example learns only its assistant turns: about 300 tokens at the end.
        item = {"input_ids": [100] * length, "labels": [IGNORE] * (length - 300) + [100] * 300}
        times = []
        for _ in range(3):
            t0 = time.time()
            step_loss(model, item, dev).backward()
            optim.step()
            optim.zero_grad(set_to_none=True)
            if dev.type == "xpu":
                torch.xpu.synchronize()
            times.append(time.time() - t0)
        peak = torch.xpu.max_memory_allocated() / 2**30 if dev.type == "xpu" else float("nan")
        print(json.dumps({"tokens": length, "seconds_per_step": round(min(times[1:]), 2), "peak_gb": round(peak, 2),
                          "device": dev.type}), flush=True)


def train(args: argparse.Namespace) -> None:
    dev = device()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    tokenizer = AutoTokenizer.from_pretrained(args.base)
    rows = [json.loads(line) for line in Path(args.data).read_text(encoding="utf-8").splitlines() if line.strip()]
    items = [item for item in (encode(tokenizer, row, args.max_len) for row in rows) if item]
    print(json.dumps({"examples": len(rows), "used": len(items), "skipped_too_long": len(rows) - len(items),
                      "device": dev.type}), flush=True)
    state_file = out / "trainer_state.json"
    resume = out if args.resume and state_file.exists() else None
    model = load_model(args.base, args.rank, resume, dev)
    params = [p for p in model.parameters() if p.requires_grad]
    optim = torch.optim.AdamW(params, lr=args.lr, weight_decay=0.0)
    total = math.ceil(len(items) * args.epochs / args.accumulate)
    warmup = max(1, total // 20)

    def lr_at(step: int) -> float:
        if step < warmup:
            return args.lr * (step + 1) / warmup
        return args.lr * 0.5 * (1 + math.cos(math.pi * (step - warmup) / max(1, total - warmup)))

    step = 0
    if resume is not None:
        step = json.loads(state_file.read_text())["step"]
        optim.load_state_dict(torch.load(out / "optimizer.pt", map_location=dev))
    order = [i for epoch in range(math.ceil(args.epochs))
             for i in random.Random(args.seed + epoch).sample(range(len(items)), len(items))]
    order = order[: total * args.accumulate]
    log = (out / "train_log.jsonl").open("a", encoding="utf-8")
    model.train()
    t0 = time.time()
    running = 0.0
    for update in range(step, total):
        for param_group in optim.param_groups:
            param_group["lr"] = lr_at(update)
        loss_sum = 0.0
        for k in range(args.accumulate):
            loss = step_loss(model, items[order[update * args.accumulate + k]], dev) / args.accumulate
            loss.backward()
            loss_sum += loss.item()
            del loss
            # Conversations differ in length, so cached blocks fragment; the first real run ran out of memory on
            # 2026-12-10 with 726 MB reserved but unused. Releasing the cache costs little next to a 30 s step.
            if dev.type == "xpu":
                torch.xpu.empty_cache()
        torch.nn.utils.clip_grad_norm_(params, 1.0)
        optim.step()
        optim.zero_grad(set_to_none=True)
        running = loss_sum if update == step else 0.9 * running + 0.1 * loss_sum
        done = update + 1
        record = {"step": done, "of": total, "loss": round(loss_sum, 4), "avg_loss": round(running, 4),
                  "lr": lr_at(update), "elapsed_min": round((time.time() - t0) / 60, 1)}
        log.write(json.dumps(record) + "\n")
        log.flush()
        if done % args.log_every == 0 or done == total:
            print(json.dumps(record), flush=True)
        if done % args.save_steps == 0 or done == total:
            model.save_pretrained(out)
            torch.save(optim.state_dict(), out / "optimizer.pt")
            state_file.write_text(json.dumps({"step": done, "total": total}))
    tokenizer.save_pretrained(out)
    print(json.dumps({"finished": True, "steps": total, "adapter": str(out)}), flush=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--base", required=True)
    parser.add_argument("--data")
    parser.add_argument("--out")
    parser.add_argument("--max-len", type=int, default=3584)
    parser.add_argument("--epochs", type=float, default=2.0)
    parser.add_argument("--lr", type=float, default=2e-4)
    parser.add_argument("--rank", type=int, default=16)
    parser.add_argument("--accumulate", type=int, default=8)
    parser.add_argument("--save-steps", type=int, default=25)
    parser.add_argument("--log-every", type=int, default=1)
    parser.add_argument("--seed", type=int, default=7)
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--benchmark", help="comma-separated sequence lengths; measures speed and memory only")
    args = parser.parse_args()
    if args.benchmark:
        benchmark(args)
    elif args.data and args.out:
        train(args)
    else:
        parser.error("--data and --out are required unless --benchmark is given")


if __name__ == "__main__":
    main()
