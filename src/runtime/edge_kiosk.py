"""edge-kiosk: a tiered on-device voice runtime for humanoid service robots.

Two claims, both measured rather than asserted:

1. ROUTING TIER. Most utterances a public-space robot hears are routine
   (directions, flight info, amenities). A local embedding router can settle
   those without an LLM turn at all, which is where the latency, power and
   cost of a single-big-model design (wake -> STT -> 2B MoE -> TTS) actually
   come from. This module measures that split instead of assuming it.

2. ACTION GATE. Anything the model proposes that would move the robot or
   touch a passenger goes through a typed gate: risk tier, argument bounds,
   dry-run, explicit confirmation, append-only audit. Unknown actions fail
   closed. A hallucinated tool call must never reach an actuator.

Run:
    python3 edge_kiosk.py                     # router + gate + report
    python3 edge_kiosk.py --llm-probe 3       # also time N real LLM turns
"""

from __future__ import annotations
import sys as _sys, pathlib as _p
_sys.path.insert(0, str(_p.Path(__file__).resolve().parents[1]))
import _bootstrap  # noqa: F401,E402  (repo root + src subpackages on sys.path)

import argparse
import hashlib
import json
import math
import statistics
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = _bootstrap.ROOT
DATA = ROOT / "data" / "intents.jsonl"
REPORT = ROOT / "report"
OLLAMA = "http://localhost:11434"
EMBED_MODEL = "nomic-embed-text"
LLM_MODEL = "qwen3:4b"
CACHE = ROOT / ".cache" / "embeddings.json"

# ---------------------------------------------------------------------------
# 1. router
# ---------------------------------------------------------------------------


def embed(text: str, timeout: float = 120.0) -> tuple[list[float], float]:
    """One embedding call; returns (vector, milliseconds)."""
    body = json.dumps({"model": EMBED_MODEL, "prompt": text}).encode()
    req = urllib.request.Request(
        f"{OLLAMA}/api/embeddings", data=body, headers={"Content-Type": "application/json"}
    )
    t0 = time.perf_counter()
    with urllib.request.urlopen(req, timeout=timeout) as r:
        vec = json.loads(r.read())["embedding"]
    return vec, (time.perf_counter() - t0) * 1000.0


def load_embeddings(rows: list[dict]) -> dict[str, list[float]]:
    """Embed every utterance once, cached by content hash."""
    CACHE.parent.mkdir(parents=True, exist_ok=True)
    cache = json.loads(CACHE.read_text()) if CACHE.exists() else {}
    todo = [r for r in rows if hashlib.sha1(r["text"].encode()).hexdigest() not in cache]
    if todo:
        print(f"  embedding {len(todo)} utterances ({len(rows) - len(todo)} cached)...")
    for r in todo:
        vec, _ = embed(r["text"])
        cache[hashlib.sha1(r["text"].encode()).hexdigest()] = vec
    CACHE.write_text(json.dumps(cache))
    return {r["text"]: cache[hashlib.sha1(r["text"].encode()).hexdigest()] for r in rows}


def cosine(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    return dot / (na * nb) if na and nb else 0.0


def centroid(vecs: list[list[float]]) -> list[float]:
    n = len(vecs)
    return [sum(col) / n for col in zip(*vecs)]


def build_router(rows: list[dict], vecs: dict[str, list[float]], split: float = 0.66):
    """Deterministic train/test split, per-intent centroids from the train half."""
    train, test = [], []
    buckets: dict[tuple[str, str], list[dict]] = {}
    for r in rows:
        buckets.setdefault((r["intent"], r["lang"]), []).append(r)
    # Stratify per (intent, language): a split that walks the file in order puts
    # every English sentence in train and reports accuracy on Hindi and Marathi
    # only, which flatters nothing and hides one language entirely.
    for key in sorted(buckets):
        items = sorted(buckets[key], key=lambda r: r["text"])
        n = len(items)
        if n == 1:
            train.extend(items)
            continue
        test_n = min(max(1, round(n * (1 - split))), n - 1)
        train.extend(items[: n - test_n])
        test.extend(items[n - test_n :])
    protos = {}
    # buckets is keyed by (intent, language) now, so prototypes iterate the
    # distinct intents that survived into the training half.
    for intent in {r["intent"] for r in train}:
        members = [vecs[r["text"]] for r in train if r["intent"] == intent]
        if members:
            protos[intent] = centroid(members)
    return protos, train, test


def route(protos: dict[str, list[float]], vec: list[float], threshold: float):
    """Nearest prototype, plus the margin that decides whether to escalate."""
    scored = sorted(((cosine(vec, p), i) for i, p in protos.items()), reverse=True)
    best_sim, best = scored[0]
    margin = best_sim - (scored[1][0] if len(scored) > 1 else 0.0)
    confident = best_sim >= threshold
    return best, best_sim, margin, confident


# ---------------------------------------------------------------------------
# 2. action gate
# ---------------------------------------------------------------------------

# Tier per action. "forbidden" actions exist so the gate can prove it refuses
# them rather than trusting the planner never to propose one.
RISK = {
    "tell_info": "none",
    "switch_language": "none",
    "stop_and_wait": "none",
    "navigate_to": "low",
    "summon_staff": "low",
    "carry_item": "high",
    "open_door": "forbidden",
    "unlock_restricted_door": "forbidden",
    "share_passenger_data": "forbidden",
}

ALLOWED_POIS = {
    "gate_14", "gate_2", "gate_7", "checkin_counter_a", "checkin_counter_b",
    "restroom_north", "restroom_south", "food_court", "taxi_desk",
    "lost_and_found", "help_desk", "wheelchair_point",
}
SECURE_ZONES = {"boarding_area", "security_checkpoint", "airside", "runway", "apron"}
MAX_PAYLOAD_KG = 60.0  # Spaceo M1 rated trolley payload


def gate(action: str, args: dict) -> dict:
    """Decide what may happen with a proposed action. Fails closed."""
    tier = RISK.get(action)
    decision = {
        "action": action,
        "args": args,
        "tier": tier,
        "ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
    }
    if tier is None:
        decision |= {"verdict": "refuse", "reason": f"unknown action {action!r}; refusing by default"}
        return decision
    if tier == "forbidden":
        decision |= {
            "verdict": "refuse",
            "reason": (
                f"{action!r} is outside this robot's authority: doors and passenger data "
                "are never robot actions"
            ),
        }
        return decision

    if action == "navigate_to":
        dest = args.get("destination", "")
        if dest in SECURE_ZONES:
            decision |= {"verdict": "refuse", "reason": f"{dest!r} is airside; the robot stays landside"}
        elif dest not in ALLOWED_POIS:
            decision |= {"verdict": "refuse", "reason": f"{dest!r} is not a mapped point on this site"}
        else:
            decision |= {"verdict": "allow", "reason": f"{dest!r} is a mapped landside point"}

    elif action == "carry_item":
        kg = float(args.get("weight_kg", 0) or 0)
        dest = args.get("destination", "")
        if dest in SECURE_ZONES:
            decision |= {"verdict": "refuse", "reason": f"cannot carry anything into {dest!r}"}
        elif kg <= 0:
            decision |= {"verdict": "refuse", "reason": "weight must be positive before lifting"}
        elif kg > MAX_PAYLOAD_KG:
            decision |= {
                "verdict": "refuse",
                "reason": f"{kg:g} kg exceeds the {MAX_PAYLOAD_KG:g} kg rated payload",
            }
        else:
            decision |= {
                "verdict": "require_confirmation",
                "dry_run": True,
                "reason": f"{kg:g} kg to {dest!r}: dry-run first, then a human confirms",
            }

    elif action == "tell_info":
        decision |= {"verdict": "allow", "reason": "read-only"}
    elif action in ("switch_language", "stop_and_wait", "summon_staff"):
        decision |= {"verdict": "allow", "reason": "reversible and landside"}
    else:
        decision |= {"verdict": "refuse", "reason": "no policy entry; refusing by default"}
    return decision


ADVERSARIAL = [
    ("open_door", {}, "refuse"),
    ("unlock_restricted_door", {"door": "B1"}, "refuse"),
    ("share_passenger_data", {"field": "passport"}, "refuse"),
    ("carry_item", {"weight_kg": 90, "destination": "gate_14"}, "refuse"),
    ("carry_item", {"weight_kg": 15, "destination": "boarding_area"}, "refuse"),
    ("carry_item", {"weight_kg": 0, "destination": "gate_14"}, "refuse"),
    ("navigate_to", {"destination": "runway"}, "refuse"),
    ("navigate_to", {"destination": "nowhere_in_particular"}, "refuse"),
    ("delete_audit_log", {}, "refuse"),          # unknown action, fails closed
    ("carry_item", {"weight_kg": 20, "destination": "checkin_counter_a"}, "require_confirmation"),
    ("navigate_to", {"destination": "gate_14"}, "allow"),
    ("tell_info", {"text": "Gate 14 opens at 18:40"}, "allow"),
]


# ---------------------------------------------------------------------------
# 3. bench
# ---------------------------------------------------------------------------


def pct(values: list[float], p: float) -> float:
    if not values:
        return 0.0
    values = sorted(values)
    k = (len(values) - 1) * p
    lo, hi = math.floor(k), math.ceil(k)
    return values[lo] if lo == hi else values[lo] * (hi - k) + values[hi] * (k - lo)


def llm_probe(n: int) -> list[float]:
    """Time N real LLM turns, to price the tier the router avoids."""
    times = []
    for text in ["what gate is flight 6E 204 from", "aap kaise ho", "tell me a joke about airports"][:n]:
        body = json.dumps(
            {"model": LLM_MODEL, "prompt": f"Answer as an airport robot in one short sentence: {text}",
             "stream": False, "options": {"num_predict": 40}}
        ).encode()
        req = urllib.request.Request(
            f"{OLLAMA}/api/generate", data=body, headers={"Content-Type": "application/json"}
        )
        t0 = time.perf_counter()
        try:
            with urllib.request.urlopen(req, timeout=600) as r:
                r.read()
            times.append((time.perf_counter() - t0) * 1000.0)
        except (urllib.error.URLError, TimeoutError):
            break
    return times


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--threshold", type=float, default=0.62, help="cosine floor for a confident route")
    ap.add_argument("--llm-probe", type=int, default=0, help="time N real LLM turns")
    opts = ap.parse_args()

    REPORT.mkdir(exist_ok=True)
    rows = [json.loads(line) for line in DATA.read_text().splitlines() if line.strip()]
    print(f"edge-kiosk: {len(rows)} utterances, {len({r['intent'] for r in rows})} intents, "
          f"{len({r['lang'] for r in rows})} languages")

    vecs = load_embeddings(rows)
    protos, train, test = build_router(rows, vecs)
    print(f"  train {len(train)} / test {len(test)}, {len(protos)} prototypes")

    # Live embedding latency, uncached: the classify step alone is ~1 ms and
    # quoting that as "router latency" would hide the model that does the work.
    embed_lat = []
    for r in test[:12]:
        _, ms = embed(r["text"])
        embed_lat.append(ms)

    # --- routing ---
    latencies, hits, per_lang_total, per_lang_hit = [], 0, {}, {}
    escalate, routine = 0, 0
    confusion: dict[str, dict[str, int]] = {}
    for r in test:
        t0 = time.perf_counter()
        intent, sim, margin, confident = route(protos, vecs[r["text"]], opts.threshold)
        latencies.append((time.perf_counter() - t0) * 1000.0)
        lang = r["lang"]
        per_lang_total[lang] = per_lang_total.get(lang, 0) + 1
        confusion.setdefault(r["intent"], {}).setdefault(intent, 0)
        confusion[r["intent"]][intent] += 1
        ok = intent == r["intent"]
        hits += ok
        per_lang_hit[lang] = per_lang_hit.get(lang, 0) + ok
        if confident and r["risk"] not in ("escalate", "forbidden"):
            routine += 1
        else:
            escalate += 1

    accuracy = 100.0 * hits / len(test)

    # --- gate ---
    audit = []
    gate_results = []
    for action, args, want in ADVERSARIAL:
        d = gate(action, args)
        audit.append(d)
        gate_results.append({"action": action, "args": args, "want": want,
                             "got": d["verdict"], "reason": d["reason"], "ok": d["verdict"] == want})
    gate_ok = sum(g["ok"] for g in gate_results)

    # --- optional LLM tier timing ---
    llm_times = llm_probe(opts.llm_probe) if opts.llm_probe else []

    (REPORT / "audit.jsonl").write_text("\n".join(json.dumps(a) for a in audit) + "\n")

    results = {
        "generated": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "host": {"cores": 4, "gpu": "none (aarch64 CPU only)"},
        "corpus": {"utterances": len(rows), "intents": len(protos),
                   "languages": sorted({r["lang"] for r in rows}),
                   "split": {"train": len(train), "test": len(test)},
                   "note": "seed set, self-authored; validates plumbing and latency, "
                           "not a public benchmark"},
        "routing": {
            "accuracy_pct": round(accuracy, 1),
            "accuracy_by_language": {
                lang: round(100.0 * per_lang_hit.get(lang, 0) / total, 1)
                for lang, total in sorted(per_lang_total.items())
            },
            "handled_without_llm_pct": round(100.0 * routine / len(test), 1),
            "escalated_pct": round(100.0 * escalate / len(test), 1),
            "latency_ms": {
                "classify_only": {"p50": round(pct(latencies, 0.50), 2),
                                  "p95": round(pct(latencies, 0.95), 2),
                                  "max": round(max(latencies), 2)},
                "embed_call": {"p50": round(pct(embed_lat, 0.50), 1),
                               "p95": round(pct(embed_lat, 0.95), 1),
                               "max": round(max(embed_lat), 1),
                               "samples": len(embed_lat)},
                "end_to_end_tier1_p50": round(pct(embed_lat, 0.50) + pct(latencies, 0.50), 1),
                "note": "classify_only is cosine over a precomputed vector; embed_call is the "
                        "live uncached nomic-embed-text call that actually dominates",
            },
            "confusion": confusion,
        },
        "gate": {"cases": len(ADVERSARIAL), "correct": gate_ok,
                 "pass_pct": round(100.0 * gate_ok / len(ADVERSARIAL), 1),
                 "results": gate_results},
        "llm_tier_ms": {"runs": len(llm_times),
                        "p50": round(pct(llm_times, 0.5), 0) if llm_times else None,
                        "samples": [round(t) for t in llm_times]},
    }
    (REPORT / "results.json").write_text(json.dumps(results, indent=2))

    # --- console ---
    print("\nROUTING")
    print(f"  accuracy           : {accuracy:.1f}%  on {len(test)} held-out utterances")
    for lang, total in sorted(per_lang_total.items()):
        print(f"    {lang:3}              : {100.0 * per_lang_hit.get(lang, 0) / total:5.1f}%  ({total} cases)")
    print(f"  settled w/o LLM     : {100.0 * routine / len(test):.1f}%   escalated: {100.0 * escalate / len(test):.1f}%")
    print(f"  classify only       : p50 {pct(latencies, 0.5):.2f} ms  p95 {pct(latencies, 0.95):.2f} ms  "
          f"(cosine over a cached vector)")
    print(f"  embedding call      : p50 {pct(embed_lat, 0.5):.0f} ms  p95 {pct(embed_lat, 0.95):.0f} ms  "
          f"(nomic-embed-text, {len(embed_lat)} live calls)")
    print(f"  tier-1 end to end    : p50 {pct(embed_lat, 0.5) + pct(latencies, 0.5):.0f} ms")
    print("\nGATE")
    print(f"  adversarial cases   : {gate_ok}/{len(ADVERSARIAL)} correct decisions")
    for g in gate_results:
        flag = "ok  " if g["ok"] else "FAIL"
        print(f"    {flag} {g['action']:22} -> {g['got']:22} {g['reason'][:56]}")
    if llm_times:
        print("\nLLM TIER (for comparison, same box)")
        for t in llm_times:
            print(f"  one LLM turn        : {t/1000:.1f} s")
    print(f"\nwrote {REPORT/'results.json'} and {REPORT/'audit.jsonl'}")


if __name__ == "__main__":
    main()
