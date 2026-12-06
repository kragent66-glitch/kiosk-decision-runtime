"""One OpenAI-compatible chat call, several free places to make it.

Groq's own free tier (30 req/min, 1000/day) runs dry fast, so the primary route is the
local Omniroute gateway, which proxies the same gpt-oss-120b on a different quota. Nous
inference is the next fallback, and direct Groq the last resort.

The gateway answers with SSE even when `stream` is false, so both framings are parsed.
Nothing here is allowed to hang: every call carries a deadline and the caller always gets
either a result or a structured error it can fall back from.
"""

from __future__ import annotations
import sys as _sys, pathlib as _p
_sys.path.insert(0, str(_p.Path(__file__).resolve().parents[1]))
import _bootstrap  # noqa: F401,E402  (repo root + src subpackages on sys.path)

import json
import re
import time
from pathlib import Path

import httpx

ENV = Path("/home/ubuntu/.hermes/.env")

PROVIDERS = [
    # Google's OpenAI-compatible endpoint is the reliable free route.
    # Measured on this box: gemini-3.8-flash and 3.7-flash are thinking-first and took
    # 36-48 s with truncated output on the free tier, which cannot sit inside a voice
    # turn. 3.5-flash-lite answers in ~1.4 s complete. gpt-oss on Groq is faster still
    # (~375 ms) but its quota dried up, and the local Omniroute gateway proxies that same
    # quota and truncates bodies at ~171 bytes.
    {"name": "google", "base": "https://generativelanguage.googleapis.com/v1beta/openai",
     "key_env": "GEMINI_API_KEY", "model": "gemini-3.5-flash-lite"},
    {"name": "google-2.5", "base": "https://generativelanguage.googleapis.com/v1beta/openai",
     "key_env": "GEMINI_API_KEY", "model": "gemini-2.5-flash-lite"},
    {"name": "groq", "base": "https://api.groq.com/openai/v1",
     "key_env": "GROQ_API_KEY", "model": "openai/gpt-oss-120b"},
]

_cache_keys: dict[str, str | None] = {}


def key_for(env_name: str) -> str | None:
    if env_name in _cache_keys:
        return _cache_keys[env_name]
    try:
        m = re.search(rf"^{env_name}\s*=\s*(.+)$", ENV.read_text(), re.M)
    except OSError:
        m = None
    val = m.group(1).strip().strip('"').strip("'") if m else None
    _cache_keys[env_name] = val
    return val


def _parse_body(resp: httpx.Response) -> tuple[str, str, dict, bool]:
    """Return (text, usage) from either a plain JSON body or an SSE stream."""
    raw = resp.read().decode("utf-8", "replace")
    if raw.lstrip().startswith("data:"):
        text, reasoning, usage = "", "", {}
        finished = False
        for line in raw.splitlines():
            line = line.strip()
            if not line.startswith("data:"):
                continue
            chunk = line[5:].strip()
            if chunk == "[DONE]":
                finished = True
                break
            try:
                j = json.loads(chunk)
            except json.JSONDecodeError:
                continue
            if j.get("usage"):
                usage = j["usage"]
            choice = (j.get("choices") or [{}])[0] or {}
            delta = choice.get("delta", {}) or {}
            text += delta.get("content") or ""
            reasoning += delta.get("reasoning_content") or ""
            if choice.get("finish_reason") in ("stop", "length"):
                finished = True
        return text, reasoning, usage, finished
    try:
        j = json.loads(raw)
    except json.JSONDecodeError:
        return "", "", {}, False
    msg_obj = (j.get("choices") or [{}])[0].get("message", {}) or {}
    return (msg_obj.get("content") or "",
            msg_obj.get("reasoning_content") or "",
            j.get("usage") or {}, True)


def chat(messages: list[dict], *, json_mode: bool = False, max_tokens: int = 256,
         budget_s: float = 4.0, temperature: float = 0.0,
         providers: list[dict] | None = None) -> dict:
    """Ask the first provider that answers, inside one shared deadline.

    Returns {"text", "provider", "model", "total_ms", "prompt_tokens",
             "completion_tokens"} on success, or {"error"} if every route failed.
    """
    deadline = time.perf_counter() + budget_s
    errors = []
    for prov in (providers or PROVIDERS):
        remaining = deadline - time.perf_counter()
        if remaining <= 0.05:
            errors.append("deadline exhausted before " + prov["name"])
            break
        key = key_for(prov["key_env"])
        if not key:
            errors.append(f"{prov['name']}: no key")
            continue
        payload = {
            "model": prov["model"], "messages": messages, "temperature": temperature,
            # gpt-oss reasons first; too small a budget yields reasoning with no answer
            "max_tokens": max(96, max_tokens),
            # gpt-oss reasons before answering; low effort keeps it inside a turn budget
            "reasoning_effort": "low",
        }
        if json_mode:
            payload["response_format"] = {"type": "json_object"}
        t0 = time.perf_counter()
        try:
            per_route = max(0.4, min(remaining, budget_s))
            with httpx.Client(timeout=per_route) as c:
                r = c.post(f"{prov['base']}/chat/completions",
                           headers={"Authorization": f"Bearer {key}",
                                    "Content-Type": "application/json"},
                           json=payload)
            ms = 1000 * (time.perf_counter() - t0)
            if r.status_code >= 400:
                errors.append(f"{prov['name']} {prov['model']}: HTTP {r.status_code} "
                              f"{r.read().decode('utf-8', 'replace')[:80]}")
                continue
            text, reasoning, usage, finished = _parse_body(r)
            if not text.strip():
                errors.append(
                    f"{prov['name']}: no answer content "
                    f"({len(reasoning)} chars of reasoning only)")
                continue
            # A proxy that closes mid-stream hands back half a sentence, which is worse
            # than a fallback: refuse it and let the next route answer.
            if not finished:
                errors.append(f"{prov['name']}: truncated stream ({len(text)} chars, "
                              f"no finish_reason)")
                continue
            return {"text": text.strip(), "provider": prov["name"],
                    "model": prov["model"], "total_ms": ms,
                    "prompt_tokens": int(usage.get("prompt_tokens") or 0),
                    "completion_tokens": int(usage.get("completion_tokens") or 0)}
        except (httpx.HTTPError, httpx.TimeoutException, OSError) as exc:
            errors.append(f"{prov['name']}: {type(exc).__name__}")
            continue
    return {"error": "; ".join(errors)[:300]}


def json_chat(system: str, user: str, *, max_tokens: int = 512,
              budget_s: float = 4.0,
              providers: list[dict] | None = None) -> tuple[dict, dict]:
    """JSON-mode call with tolerant parsing. Returns (parsed, meta)."""
    out = chat([{"role": "system", "content": system}, {"role": "user", "content": user}],
               json_mode=True, max_tokens=max_tokens, budget_s=budget_s,
               providers=providers)
    if out.get("error"):
        return {}, out
    text = out["text"]
    try:
        parsed = json.loads(text)
    except json.JSONDecodeError:
        m = re.search(r"\{.*\}", text, re.S)
        try:
            parsed = json.loads(m.group(0)) if m else {}
        except json.JSONDecodeError:
            parsed = {}
    out["parsed"] = parsed
    return parsed, out
