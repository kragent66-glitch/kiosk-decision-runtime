"""Look at a screenshot using a free provider, never the paid vision endpoint.

The app itself spends Gemini's free quota, so burning the same quota on design review is
self-defeating. Order of preference: local Omniroute vision routes first (free), then any
Nous model that accepts images. Images are downscaled and JPEG-encoded to keep the payload
small, and a reply that looks cut off mid-sentence is reported as truncated rather than
silently used as a critique.
"""
from __future__ import annotations
import sys as _sys, pathlib as _p
_sys.path.insert(0, str(_p.Path(__file__).resolve().parents[1]))
import _bootstrap  # noqa: F401,E402  (repo root + src subpackages on sys.path)

import base64
import io
import json
import os
import sys
from pathlib import Path

import httpx
from PIL import Image

ENV = Path.home() / ".hermes" / ".env"
OMNI = "http://127.0.0.1:20128/v1/chat/completions"
NOUS = "https://inference-api.nousresearch.com/v1/chat/completions"


def env(name: str) -> str:
    if os.environ.get(name):
        return os.environ[name]
    for line in ENV.read_text().splitlines():
        if line.startswith(name + "="):
            return line.split("=", 1)[1].strip().strip('"').strip("'")
    return ""


def shrink(path: str, width: int = 1000, quality: int = 82) -> tuple[str, str]:
    im = Image.open(path).convert("RGB")
    if im.width > width:
        im = im.resize((width, round(im.height * width / im.width)), Image.LANCZOS)
    buf = io.BytesIO()
    im.save(buf, format="JPEG", quality=quality, optimize=True)
    return base64.b64encode(buf.getvalue()).decode(), f"{im.width}x{im.height}"


def ask(url: str, key: str, model: str, b64: str, question: str, timeout: float = 150):
    body = {
        "model": model,
        "max_tokens": 1200,
        "temperature": 0.2,
        "messages": [{"role": "user", "content": [
            {"type": "text", "text": question},
            {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64}"}},
        ]}],
    }
    headers = {"Content-Type": "application/json"}
    if key:
        headers["Authorization"] = f"Bearer {key}"
    r = httpx.post(url, json=body, headers=headers, timeout=timeout)
    if r.status_code != 200:
        return None, f"HTTP {r.status_code}: {r.text[:160]}"
    d = r.json()
    try:
        txt = d["choices"][0]["message"]["content"] or ""
    except (KeyError, IndexError):
        return None, f"unexpected shape: {json.dumps(d)[:160]}"
    return txt, None


def looks_truncated(txt: str) -> bool:
    t = txt.rstrip()
    return bool(t) and not t.endswith((".", "!", "?", '"', ")", "*", "-", ":", "`"))


def look(path: str, question: str) -> str:
    b64, dims = shrink(path)
    attempts = [
        ("omniroute auto/vision", OMNI, env("OMNIROUTE_API_KEY"), "auto/vision"),
        ("omniroute llama-4-scout", OMNI, env("OMNIROUTE_API_KEY"),
         "groq/meta-llama/llama-4-scout-17b-16e-instruct"),
        ("omniroute auto/best-vision", OMNI, env("OMNIROUTE_API_KEY"), "auto/best-vision"),
    ]
    problems = []
    for label, url, key, model in attempts:
        try:
            txt, err = ask(url, key, model, b64, question)
        except Exception as exc:                     # network, timeout, bad gateway
            txt, err = None, f"{type(exc).__name__}: {exc}"
        if err:
            problems.append(f"{label}: {err}")
            continue
        if not txt.strip():
            problems.append(f"{label}: empty reply")
            continue
        if looks_truncated(txt):
            problems.append(f"{label}: truncated reply ({txt[-40]!r})")
            continue
        print(f"[{label} · {dims}]", file=sys.stderr)
        return txt
    raise SystemExit("no free vision provider worked:\n  " + "\n  ".join(problems))


if __name__ == "__main__":
    print(look(sys.argv[1], sys.argv[2]))
