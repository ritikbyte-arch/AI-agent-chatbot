"""Build the Vendor Master fine-tuning data, the held-out evaluation set and a review file of sample conversations.

Run in the app's venv from HIS_AI_Agent (it renders prompts with the agent's own code):

  .venv\\Scripts\\python.exe scripts\\finetune\\make_vendor_dataset.py --count 600

Writes
  <out>/train.jsonl, <out>/val.jsonl      conversations for train_lora_xpu.py (90 / 10 split)
  fixtures/native/vendor-golden.json      held-out cases for eval_vendor.py (own seed, includes Admin prompts)
  scripts/finetune/review/vendor_samples.md   20 conversations for the owner to read before training

All vendors, phones, GSTINs and licence numbers are synthetic.
"""

from __future__ import annotations

import argparse
import dataclasses
import json
import os
import random
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(ROOT), str(HERE)]

import vendor_scenarios
from vendor_cases import Case, render

DEFAULT_OUT = Path(os.environ.get("LOCALAPPDATA", ".")) / "HIS_AI" / "finetune" / "data"
GOLDEN = ROOT / "fixtures" / "native" / "vendor-golden.json"
REVIEW = HERE / "review" / "vendor_samples.md"


def _short(text: str, limit: int = 600) -> str:
    return text if len(text) <= limit else text[:limit] + " …"


def review_markdown(rows: list[dict], cases: list[Case]) -> str:
    out = ["# Vendor Master training samples (synthetic data)", "",
           ("Each sample is one conversation the model learns from. The system prompt, tool list and platform "
            "knowledge are left out here; they are the agent's real ones. Tool results come from the real tool code "
            "over a made-up vendor list."), ""]
    for number, (row, case) in enumerate(zip(rows, cases, strict=True), start=1):
        out += [f"## {number}. {case.scenario} · {case.language} · role {case.role}", "", f"**User:** {case.question}", ""]
        if case.history:
            out.insert(len(out) - 2, "*Earlier in the chat:* " + " / ".join(f"{t['role']}: {t['content']}" for t in case.history))
        if case.ui_context:
            out += [f"*Screen state (untrusted):* `{json.dumps(case.ui_context, ensure_ascii=False)}`", ""]
        for message in row["messages"][2 + len(case.history):]:
            if message["role"] == "assistant":
                call = message["tool_calls"][0]["function"]
                if call["name"] == "final_answer":
                    out += ["**Assistant answer:**", "", call["arguments"]["answer"], ""]
                    if call["arguments"].get("follow_ups"):
                        out += ["*Buttons:* " + " · ".join(call["arguments"]["follow_ups"]), ""]
                else:
                    kind = "Proposes change (confirmation card)" if call["name"] in ("create_update_vendor", "set_vendor_status") else "Calls"
                    out += [f"**{kind}:** `{call['name']}` `{json.dumps(call['arguments'], ensure_ascii=False)}`", ""]
            elif message["role"] == "tool":
                out += [f"*Tool result:* `{_short(message['content'])}`", ""]
    return "\n".join(out) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--count", type=int, default=600)
    parser.add_argument("--golden-count", type=int, default=150)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--seed", type=int, default=20261210)
    args = parser.parse_args()

    vendor_scenarios.use_role_pool("train")
    cases = vendor_scenarios.build(random.Random(args.seed), args.count)
    rows = [render(case) for case in cases]
    split = int(len(rows) * 0.9)
    args.out.mkdir(parents=True, exist_ok=True)
    for name, part in (("train.jsonl", rows[:split]), ("val.jsonl", rows[split:])):
        with (args.out / name).open("w", encoding="utf-8") as handle:
            for row in part:
                handle.write(json.dumps(row, ensure_ascii=False) + "\n")

    # Held out: its own seed and the Admin role, never written to the training files.
    vendor_scenarios.use_role_pool("golden")
    golden = vendor_scenarios.build(random.Random(args.seed + 1_000_003), args.golden_count)
    GOLDEN.write_text(json.dumps([dataclasses.asdict(c) for c in golden], ensure_ascii=False, indent=1) + "\n",
                      encoding="utf-8")

    # One sample of each scenario first, then more, so the review covers every situation.
    picked: list[int] = []
    seen: set[str] = set()
    for index, case in enumerate(cases):
        if case.scenario not in seen:
            seen.add(case.scenario)
            picked.append(index)
    picked += [i for i in range(len(cases)) if i not in picked][: max(0, 20 - len(picked))]
    REVIEW.parent.mkdir(parents=True, exist_ok=True)
    REVIEW.write_text(review_markdown([rows[i] for i in picked[:20]], [cases[i] for i in picked[:20]]), encoding="utf-8")

    print(json.dumps({"train": split, "val": len(rows) - split, "golden": len(golden), "out": str(args.out),
                      "scenarios": Counter(c.scenario for c in cases),
                      "languages": Counter(c.language for c in cases), "review": str(REVIEW)}, indent=1))


if __name__ == "__main__":
    main()
