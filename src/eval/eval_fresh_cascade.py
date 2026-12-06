"""Evaluate both intent heads on the fresh 130-row set, then build the cascade.

Two questions this answers that 37 rows could not:
  1. Is SetFit (78.4% @ 26 ms) actually worse than Laya (86.5% @ 406 ms), or was
     that a small-sample artefact? Answered with paired McNemar on the same items.
  2. Can SetFit carry most traffic and escalate only the ambiguous remainder,
     so the average turn costs tens of milliseconds instead of 400?

The cascade is scored honestly: covered items are charged SetFit's accuracy,
escalated items are charged Laya's accuracy, and blended latency includes the
406 ms paid on every escalation -- the trap the cascade literature warns about.
"""

from __future__ import annotations
import sys as _sys, pathlib as _p
_sys.path.insert(0, str(_p.Path(__file__).resolve().parents[1]))
import _bootstrap  # noqa: F401,E402  (repo root + src subpackages on sys.path)

import json
import math
import time
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

ROOT = _bootstrap.ROOT
FRESH = ROOT / "data" / "intent_eval_fresh.jsonl"


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    if n == 0:
        return (0.0, 0.0)
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return (round(100 * (c - h), 1), round(100 * (c + h), 1))


def mcnemar_exact(b: int, c: int) -> float:
    """Two-sided exact McNemar on discordant pairs (b = A right/B wrong)."""
    n = b + c
    if n == 0:
        return 1.0
    k = min(b, c)
    tail = sum(math.comb(n, i) for i in range(k + 1)) / (2 ** n)
    return round(min(1.0, 2 * tail), 4)


def load_fresh() -> tuple[list[str], list[str], list[str]]:
    rows = [json.loads(l) for l in FRESH.read_text().splitlines() if l.strip()]
    return ([r["state"] for r in rows],
            [r["expected"]["intent"] for r in rows],
            [r["lang"] for r in rows])


def run_setfit(texts: list[str]) -> tuple[list[str], np.ndarray, list[str], float]:
    from setfit import SetFitModel
    model = SetFitModel.from_pretrained(str(ROOT / "models" / "setfit-intent"))
    labels = list(getattr(model, "labels", []) or [])
    if not labels:
        labels = list(model.model_head.classes_)
    t0 = time.perf_counter()
    probs = np.asarray(model.predict_proba(texts), dtype=float)
    ms_per_row = 1000 * (time.perf_counter() - t0) / len(texts)
    preds = [labels[int(i)] for i in probs.argmax(axis=1)]
    conf = probs.max(axis=1)
    return preds, conf, labels, round(ms_per_row, 2)


def run_laya(texts: list[str]) -> tuple[list[str], float]:
    import laya
    from analyze_authority import choice_of, INTENT_Q
    agent = laya.load(str(ROOT / "models" / "laya-kiosk-full"))
    t0 = time.perf_counter()
    out = agent.decide_batch(texts, questions={"intent": INTENT_Q},
                             max_len=384, head_max_len=224)
    ms_per_row = 1000 * (time.perf_counter() - t0) / len(texts)
    return [choice_of(o, "intent") for o in out], round(ms_per_row, 1)


def breakdown(preds, truth, langs, key) -> dict:
    groups = defaultdict(lambda: [0, 0])
    for p, t, lg in zip(preds, truth, langs):
        g = lg if key == "lang" else t
        groups[g][1] += 1
        groups[g][0] += int(p == t)
    return {k: {"correct": v[0], "n": v[1], "acc_pct": round(100 * v[0] / v[1], 1)}
            for k, v in sorted(groups.items())}


def main() -> None:
    texts, truth, langs = load_fresh()
    print(f"fresh eval: {len(texts)} rows | {len(set(truth))} intents | "
          f"{dict(sorted(Counter(langs).items()))}")

    sf_pred, sf_conf, labels, sf_ms = run_setfit(texts)
    print(f"setfit: {sf_ms} ms/row (batched)")
    ly_pred, ly_ms = run_laya(texts)
    print(f"laya:   {ly_ms} ms/row (batched)")

    sf_ok = [p == t for p, t in zip(sf_pred, truth)]
    ly_ok = [p == t for p, t in zip(ly_pred, truth)]
    n = len(truth)
    sf_acc, ly_acc = sum(sf_ok), sum(ly_ok)
    print(f"\nSetFit {sf_acc}/{n} = {100*sf_acc/n:.1f}%  CI {wilson(sf_acc, n)}")
    print(f"Laya   {ly_acc}/{n} = {100*ly_acc/n:.1f}%  CI {wilson(ly_acc, n)}")

    b = sum(1 for a, c in zip(sf_ok, ly_ok) if a and not c)   # setfit right, laya wrong
    c = sum(1 for a, c in zip(sf_ok, ly_ok) if c and not a)   # laya right, setfit wrong
    print(f"discordant: setfit-only-right={b} laya-only-right={c} "
          f"McNemar p={mcnemar_exact(b, c)}")

    print("\nper language:")
    for name, preds in (("setfit", sf_pred), ("laya", ly_pred)):
        print(f"  {name:7}", {k: f"{v['acc_pct']}% ({v['correct']}/{v['n']})"
                               for k, v in breakdown(preds, truth, langs, "lang").items()})

    # ---- cascade sweep ----
    escal_ms = ly_ms  # paid in addition whenever we escalate
    curve = []
    for tau in (0.0, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 0.95, 0.99):
        covered = sf_conf >= tau
        n_cov = int(covered.sum())
        cov_ok = sum(1 for i in range(n) if covered[i] and sf_ok[i])
        esc_ok = sum(1 for i in range(n) if not covered[i] and ly_ok[i])
        acc = 100 * (cov_ok + esc_ok) / n
        latency = sf_ms + (1 - n_cov / n) * escal_ms
        curve.append({
            "tau": tau,
            "coverage_pct": round(100 * n_cov / n, 1),
            "escalation_pct": round(100 * (1 - n_cov / n), 1),
            "acc_covered_pct": round(100 * cov_ok / n_cov, 1) if n_cov else None,
            "cascade_acc_pct": round(acc, 1),
            "blended_ms": round(latency, 1),
        })

    print("\ncascade (covered by SetFit, remainder to Laya):")
    print("  tau   cover   escal   acc@covered   cascade acc   blended ms")
    for r in curve:
        print(f"  {r['tau']:<5} {r['coverage_pct']:>5}%  {r['escalation_pct']:>5}%  "
              f"{str(r['acc_covered_pct']):>10}%   {r['cascade_acc_pct']:>10}%   "
              f"{r['blended_ms']:>9}")

    best = max(curve, key=lambda r: (r["cascade_acc_pct"], -r["blended_ms"]))
    print(f"\nbest cascade: tau={best['tau']} -> {best['cascade_acc_pct']}% at "
          f"{best['blended_ms']} ms blended (escalating {best['escalation_pct']}%)")

    out = {
        "fresh_eval": {"rows": n, "intents": len(set(truth)),
                       "langs": dict(Counter(langs))},
        "setfit": {"correct": sf_acc, "acc_pct": round(100 * sf_acc / n, 1),
                   "ci95": wilson(sf_acc, n), "batch_ms_per_row": sf_ms},
        "laya": {"correct": ly_acc, "acc_pct": round(100 * ly_acc / n, 1),
                 "ci95": wilson(ly_acc, n), "batch_ms_per_row": ly_ms,
                 "head_max_len": 224},
        "paired": {"setfit_only_right": b, "laya_only_right": c,
                   "mcnemar_p": mcnemar_exact(b, c)},
        "by_language": {
            "setfit": breakdown(sf_pred, truth, langs, "lang"),
            "laya": breakdown(ly_pred, truth, langs, "lang"),
        },
        "by_intent": {
            "setfit": breakdown(sf_pred, truth, langs, "intent"),
            "laya": breakdown(ly_pred, truth, langs, "intent"),
        },
        "cascade_curve": curve,
        "best_cascade": best,
        "mixed_latency_assumption": ("SetFit and Laya batch ms/row are both reported "
                                     "batched; single-item latencies measured earlier "
                                     "were 26.1 ms p50 for SetFit"),
    }
    (ROOT / "report" / "fresh_eval_cascade.json").write_text(json.dumps(out, indent=1))
    print("\nwrote report/fresh_eval_cascade.json")


if __name__ == "__main__":
    main()
