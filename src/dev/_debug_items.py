import sys as _sys, pathlib as _p
_sys.path.insert(0, str(_p.Path(__file__).resolve().parents[1]))
import _bootstrap  # noqa: F401,E402  (repo root + src subpackages on sys.path)
import json
import os

import laya.train as T

BASE = ("/home/ubuntu/.cache/huggingface/hub/models--convaiinnovations--laya/"
        "snapshots/ed6524f5ce8961e6b8dbd25004fa9b8ac8e80ec5/multilingual")

from transformers import AutoTokenizer  # noqa: E402

tokdir = os.path.join(BASE, "tokenizer")
tok = AutoTokenizer.from_pretrained(tokdir if os.path.isdir(tokdir) else BASE)
print("tokenizer:", type(tok).__name__)

rows = T.read_jsonl("data/laya_train.jsonl")
print(f"rows read: {len(rows)}")
print("first row keys:", list(rows[0]) if rows else "EMPTY")

row = rows[0]
q = row["questions"]["intent"]
print("\nraw question:", json.dumps(q)[:200])
try:
    internal = T.to_internal("intent", q)
    print("to_internal  :", json.dumps(internal, default=str)[:300])
except Exception as e:
    print("to_internal FAILED:", type(e).__name__, e)

try:
    tgt = T.target_from_gold(internal, row["gold"]["intent"])
    print("target_from_gold:", tgt)
except Exception as e:
    print("target_from_gold FAILED:", type(e).__name__, e)

items, skipped = T.items_from_rows(tok, rows, max_len=512, head_max_len=192)
print(f"\nitems={len(items)} skipped={skipped}")
if items:
    it = items[0]
    print("item keys:", list(it))
    print("target sum:", sum(it["target"]), "len:", len(it["target"]))
