"""Local image reading on CPU with moondream2. No API, no quota, no network at call time.

The cloud vision path either costs money (paid models) or silently proxies the same Gemini
free tier the app itself is spending. This runs a 1.8B model on the 4-core box instead:
slower, less eloquent, but free and repeatable.

    python look.py shot.png "your question"
"""
from __future__ import annotations
import sys as _sys, pathlib as _p
_sys.path.insert(0, str(_p.Path(__file__).resolve().parents[1]))
import _bootstrap  # noqa: F401,E402  (repo root + src subpackages on sys.path)

import sys
import time

import torch
from PIL import Image
from transformers import AutoModelForCausalLM

MODEL = "vikhyatk/moondream2"
REV = "2024-08-26"
_CACHE: dict = {}


def get_model():
    if "m" not in _CACHE:
        t0 = time.perf_counter()
        m = AutoModelForCausalLM.from_pretrained(
            MODEL, revision=REV, trust_remote_code=True,
            torch_dtype=torch.float32, low_cpu_mem_usage=True)
        m.eval()
        _CACHE["m"] = m
        _CACHE["load_s"] = round(time.perf_counter() - t0, 1)
    return _CACHE["m"], _CACHE["load_s"]


def look(path: str, question: str, max_px: int = 1100) -> str:
    m, load_s = get_model()
    im = Image.open(path).convert("RGB")
    if im.width > max_px:
        im = im.resize((max_px, round(im.height * max_px / im.width)))
    t0 = time.perf_counter()
    with torch.inference_mode():
        out = m.query(im, question)["answer"]
    print(f"[moondream2 load {load_s}s · answer {time.perf_counter()-t0:.1f}s · {im.width}x{im.height}]",
          file=sys.stderr)
    return out.strip()


if __name__ == "__main__":
    print(look(sys.argv[1], sys.argv[2]))
