"""How much of each option description was actually visible to the model?

laya/common.py:256 sets per = max(4, (head_max_len - 16) // n_options) and the
option text is truncated to that. This counts real tokens per criteria string
against the budget, so we know whether the truncation was a rounding detail or
whether the model was choosing between half-visible labels.
"""
import sys as _sys, pathlib as _p
_sys.path.insert(0, str(_p.Path(__file__).resolve().parents[1]))
import _bootstrap  # noqa: F401,E402  (repo root + src subpackages on sys.path)

import json
from pathlib import Path

from transformers import AutoTokenizer

from make_laya_data import INTENTS

BASE = ("/home/ubuntu/.cache/huggingface/hub/models--convaiinnovations--laya/"
        "snapshots/ed6524f5ce8961e6b8dbd25004fa9b8ac8e80ec5/multilingual")

tok = AutoTokenizer.from_pretrained(f"{BASE}/tokenizer")
n_opts = len(INTENTS)
print(f"options: {n_opts}\n")

print(f"{'head_max_len':>13} {'budget/option':>14} {'options truncated':>18} {'worst cut':>10}")
budgets = {}
for hml in (192, 224, 256, 320, 384):
    per = max(4, (hml - 16) // n_opts)
    budgets[hml] = per
    cut = []
    for label, desc in INTENTS.items():
        n = len(tok(desc, add_special_tokens=False)["input_ids"])
        if n > per:
            cut.append((label, n, n - per))
    worst = max((c[2] for c in cut), default=0)
    print(f"{hml:>13} {per:>14} {f'{len(cut)}/{n_opts}':>18} {f'-{worst} tok':>10}")

per_now = budgets[224]
print(f"\nAt the RUNNING config (head_max_len=224, budget {per_now} tokens/option):")
print(f"{'option':22} {'tokens':>7} {'visible':>8}  description")
tot_lost = 0
for label, desc in INTENTS.items():
    n = len(tok(desc, add_special_tokens=False)["input_ids"])
    vis = "FULL" if n <= per_now else "TRUNCATED"
    if n > per_now:
        tot_lost += n - per_now
    print(f"{label:22} {n:>7} {vis:>8}  {desc[:52]}")

total = sum(len(tok(d, add_special_tokens=False)["input_ids"]) for d in INTENTS.values())
print(f"\ntotal criteria tokens: {total}   visible: {total - tot_lost} "
      f"({100*(total-tot_lost)/total:.0f}%)   lost: {tot_lost} tokens")

# what a 6-token rewrite of each option would cost
print("\nwith criteria shortened to <=6 tokens, budget 224 fits all:", 
      all(len(tok(d, add_special_tokens=False)["input_ids"]) <= per_now for d in INTENTS.values()))
