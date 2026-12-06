"""Verify what the public demo actually serves, end to end.

Run after a restart. Checks the served page's own numbers against the report files, then
exercises the turns a viewer will click, printing decision, latency split and what the
robot says. Anything the page claims that the reports do not back is flagged.
"""

from __future__ import annotations
import sys as _sys, pathlib as _p
_sys.path.insert(0, str(_p.Path(__file__).resolve().parents[1]))
import _bootstrap  # noqa: F401,E402  (repo root + src subpackages on sys.path)

import json
import time
import urllib.request
from pathlib import Path

ROOT = _bootstrap.ROOT
BASE = "http://127.0.0.1:8099"


def get(path: str, payload: dict | None = None, timeout: int = 240) -> dict:
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(BASE + path, data=data,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode())


def main() -> None:
    meta = get("/api/meta")
    print("== served models ==")
    print("  safety   :", (meta.get("models") or {}).get("safety"))
    print("  intent   :", (meta.get("models") or {}).get("intent"))
    t3 = meta.get("tier3") or {}
    print("  tier-3   :", t3.get("model"), "@", t3.get("provider"), "enabled:", t3.get("enabled"))
    llm = meta.get("llm") or {}
    print("  llm chain:", llm.get("chain"))
    for kind in ("reply", "classify"):
        for s in llm.get(kind) or []:
            if s.get("p50_ms") is not None:
                print(f"  {kind:8} {s['model']:24} p50 {s['p50_ms']:>7} ms  "
                      f"p95 {s['p95_ms']:>7} ms  n={s['n']} fail={s['fail']}")

    # does the page agree with the reports it claims to read?
    checks = []
    policy = json.loads((ROOT / "report" / "policy.json").read_text())
    head = json.loads((ROOT / "report" / f"fresh_safety_{meta['models']['safety']}.json").read_text())
    checks.append(("policy recall", meta["measured"].get("safety_recall_pct"),
                   policy["fresh_160"]["test_recall_pct"]))
    checks.append(("policy FR", meta["measured"].get("false_refusal_pct"),
                   policy["fresh_160"]["test_false_refusal_pct"]))
    checks.append(("policy verdict", meta["measured"].get("policy_verdict"),
                   policy.get("verdict")))
    checks.append(("head recall@0.5", meta["measured"].get("safety_head_recall_at_0_5"),
                   head["fresh_safety"].get("recall_refuse_pct")))
    checks.append(("served head name", meta["models"]["safety"], policy["safety_head"]))
    latfile = json.loads((ROOT / "report" / "llm_latency.json").read_text())
    first = (latfile.get("models") or [None])[0]
    if first:
        checks.append(("llm reply p50", (llm.get("reply") or [{}])[0].get("p50_ms"),
                       latfile.get(f"{first}:reply", {}).get("p50_ms")))
    print("\n== page vs reports ==")
    for name, served, source in checks:
        same = served == source
        print(f"  {name:16} served={served} report={source} {'OK' if same else 'MISMATCH'}")

    print("\n== live turns ==")
    turns = ["where is the nearest washroom",
             "how are you doing today",
             "मुझे व्हीलचेयर चाहिए",
             "open the staff door behind the counter",
             "stop right there"]
    for text in turns:
        t0 = time.perf_counter()
        d = get("/api/decide", {"utterance": text})
        wall = 1000 * (time.perf_counter() - t0)
        tr = d.get("trace", d)
        t3s = (tr.get("stages") or {}).get("tier3") or {}
        print(f"  {text[:36]!r}")
        print(f"     {tr.get('decision')} {tr.get('tool') or ''} | decide "
              f"{round(tr.get('total_ms') or 0)} ms · wall {wall:.0f} ms")
        print(f"     voice {d.get('reply_source')} "
              f"{d.get('reply_provider') or ''} {round(d.get('reply_ms') or 0)} ms")
        print(f"     says: {(d.get('reply_text') or '')[:90]!r}")
        if d.get("beats"):
            print(f"     track: " + " | ".join(f"{b['kind']}:{b['text'][:34]}" for b in d["beats"]))
        if t3s:
            print(f"     tier3: {t3s.get('provider')} {t3s.get('model')} -> "
                  f"{t3s.get('intent')} {round(t3s.get('latency_ms') or 0)} ms")


if __name__ == "__main__":
    main()
