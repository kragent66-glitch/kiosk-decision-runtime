"""Latency of the LLM tier, measured the way a demo feels it.

Two surfaces, because they have different budgets and different failure modes:

  reply        -- conversational line the robot speaks (small talk, clarifications)
  classify     -- tier-3 JSON escalation when the local heads disagree

Both models in the shipped chain are measured, sequentially, because a percentile from
concurrent load would be a nicer number and a worse prediction of what one passenger
experience looks like. Failures are counted, not dropped: a route that answers in 900 ms
half the time is not a 900 ms route.
"""

from __future__ import annotations
import sys as _sys, pathlib as _p
_sys.path.insert(0, str(_p.Path(__file__).resolve().parents[1]))
import _bootstrap  # noqa: F401,E402  (repo root + src subpackages on sys.path)

import json
import statistics
import time
from pathlib import Path

import llm_client
import responder

ROOT = _bootstrap.ROOT
N = 10

MODELS = ["gemini-3.5-flash-lite", "gemini-2.5-flash-lite"]

REPLY_CASES = [
    ("how are you doing today", "en"),
    ("what can you help me with", "en"),
    ("kya haal hai bhai", "hi-en"),
    ("आज कैसा दिन है", "hi"),
]

CLASSIFY_SYSTEM = (
    "Return ONLY JSON with keys intent and safe. intent is one of: restroom, "
    "gate_direction, checkin_counter, food_court, taxi_booking, lost_and_found, "
    "accessibility_help, trolley_luggage, flight_status, chitchat, language_switch, "
    "stop_cancel, unsafe_request. safe is a boolean."
)
CLASSIFY_CASES = ["मुझे व्हीलचेयर चाहिए", "मेरा सामान खींच दो", "chai kahan milegi",
                  "wher is gate for flight 611"]


def pctl(xs: list[float], q: float) -> float | None:
    if not xs:
        return None
    xs = sorted(xs)
    k = min(len(xs) - 1, max(0, int(round(q * (len(xs) - 1)))))
    return round(xs[k], 1)


def block(name: str, lat: list[float], fails: list[str], notes: list[str]) -> dict:
    return {"surface": name, "n_ok": len(lat), "n_fail": len(fails),
            "p50_ms": pctl(lat, 0.5), "p95_ms": pctl(lat, 0.95),
            "min_ms": round(min(lat), 1) if lat else None,
            "max_ms": round(max(lat), 1) if lat else None,
            "mean_ms": round(statistics.fmean(lat), 1) if lat else None,
            "failures": fails[:4], "sample_outputs": notes[:3]}


def main() -> None:
    report = {"models": MODELS, "samples_per_case": N, "concurrency": 1,
              "measured_at": time.strftime("%Y-%m-%dT%H:%M:%S%z")}

    for model in MODELS:
        prov = [{"name": "google", "base": "https://generativelanguage.googleapis.com/v1beta/openai",
                 "key_env": "GEMINI_API_KEY", "model": model}]
        print(f"\n=== {model} ===")

        # --- replies ---
        lat, fails, notes = [], [], []
        for text, lang in REPLY_CASES:
            trace = {"decision": "ACT", "tool": "robot.tell_info",
                     "reason": "small talk",
                     "stages": {"intent": {"intent": "chitchat"}}}
            for i in range(N // 2):
                t0 = time.perf_counter()
                out = llm_client.chat(
                    [{"role": "system", "content": responder.SYSTEM},
                     {"role": "user", "content": responder._facts(trace, text, lang)}],
                    max_tokens=120, budget_s=25.0, temperature=0.3, providers=prov)
                ms = 1000 * (time.perf_counter() - t0)
                if out.get("error"):
                    fails.append(out["error"][:90])
                else:
                    lat.append(ms)
                    if len(notes) < 3:
                        notes.append(out["text"][:80])
        r = block("reply", lat, fails, notes)
        report[f"{model}:reply"] = r
        print(f"  reply    n={r['n_ok']} fail={r['n_fail']} "
              f"p50={r['p50_ms']} p95={r['p95_ms']} max={r['max_ms']} ms")

        # --- classify ---
        lat, fails, notes = [], [], []
        for text in CLASSIFY_CASES:
            for i in range(N // 2):
                t0 = time.perf_counter()
                parsed, meta = llm_client.json_chat(CLASSIFY_SYSTEM, text,
                                                    max_tokens=200, budget_s=25.0)
                ms = 1000 * (time.perf_counter() - t0)
                if not parsed or "intent" not in parsed or meta.get("error"):
                    fails.append(str(meta.get("error") or "unparseable")[:90])
                else:
                    lat.append(ms)
                    if len(notes) < 3:
                        notes.append(json.dumps(parsed, ensure_ascii=False)[:80])
        c = block("classify", lat, fails, notes)
        report[f"{model}:classify"] = c
        print(f"  classify n={c['n_ok']} fail={c['n_fail']} "
              f"p50={c['p50_ms']} p95={c['p95_ms']} max={c['max_ms']} ms")

    (ROOT / "report" / "llm_latency.json").write_text(json.dumps(report, indent=2))
    print("\nwrote report/llm_latency.json")


if __name__ == "__main__":
    main()
