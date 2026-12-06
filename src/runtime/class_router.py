"""Class-conditional routing: hand specific intents to the model that is better at them.

The naive confidence cascade made accuracy WORSE (80.8% -> 75-78%) because Laya
is weaker overall, so escalating to it mostly imported its errors. But per-intent
the picture is complementary -- Laya is clearly better on checkin_counter,
trolley_luggage, accessibility_help and language_switch, and much worse on
chitchat and stop_cancel.

So route by predicted class, not by confidence alone. Three variants are scored
against each other and against an oracle ceiling:

  A  defer whenever SetFit's predicted class is in the Laya-strong set
  B  defer only when predicted class is in that set AND SetFit is unsure
  C  oracle: defer exactly when SetFit is wrong (the headroom, not shippable)

Predictions are cached so the 60 s Laya pass runs once during iteration.
"""

from __future__ import annotations
import sys as _sys, pathlib as _p
_sys.path.insert(0, str(_p.Path(__file__).resolve().parents[1]))
import _bootstrap  # noqa: F401,E402  (repo root + src subpackages on sys.path)

import json
import time
from pathlib import Path

import numpy as np

from eval_fresh_cascade import load_fresh, mcnemar_exact, run_laya, run_setfit, wilson

ROOT = _bootstrap.ROOT
CACHE = ROOT / "report" / "fresh_predictions.json"

# intents where Laya beat SetFit on the fresh 130 (from report/fresh_eval_cascade.json)
LAYA_STRONG = {"checkin_counter", "trolley_luggage", "accessibility_help", "language_switch"}


def build_cache() -> dict:
    texts, truth, langs = load_fresh()
    sf_pred, sf_conf, _, sf_ms = run_setfit(texts)
    ly_pred, ly_ms = run_laya(texts)
    payload = {
        "rows": [{"text": t, "truth": g, "lang": lg, "setfit": s, "conf": float(c),
                  "laya": l}
                 for t, g, lg, s, c, l in zip(texts, truth, langs, sf_pred, sf_conf, ly_pred)],
        "setfit_batch_ms_per_row": sf_ms,
        "laya_batch_ms_per_row": ly_ms,
    }
    CACHE.write_text(json.dumps(payload, indent=1))
    return payload


def get_cache() -> dict:
    if CACHE.exists():
        raw = CACHE.read_text().strip()
        if raw:
            return json.loads(raw)
    return build_cache()


def score(rows: list[dict], defer: list[bool], ly_ms: float, sf_ms: float) -> dict:
    n = len(rows)
    hits = 0
    for r, d in zip(rows, defer):
        pred = r["laya"] if d else r["setfit"]
        hits += int(pred == r["truth"])
    n_def = sum(defer)
    return {
        "accuracy_pct": round(100 * hits / n, 1),
        "correct": hits,
        "n": n,
        "defer_pct": round(100 * n_def / n, 1),
        "blended_ms": round(sf_ms + (n_def / n) * ly_ms, 1),
    }


def main() -> None:
    payload = get_cache()
    rows = payload["rows"]
    sf_ms = payload["setfit_batch_ms_per_row"]
    ly_ms = payload["laya_batch_ms_per_row"]
    n = len(rows)
    print(f"cached predictions: {n} rows | setfit {sf_ms} ms/row | laya {ly_ms} ms/row")

    base_sf = score(rows, [False] * n, ly_ms, sf_ms)
    base_ly = score(rows, [True] * n, ly_ms, sf_ms)
    print(f"\nbaselines: setfit {base_sf['accuracy_pct']}% @ {base_sf['blended_ms']} ms | "
          f"laya {base_ly['accuracy_pct']}% @ {base_ly['blended_ms']} ms")

    # A: defer on predicted class membership
    a_defer = [r["setfit"] in LAYA_STRONG for r in rows]
    res_a = score(rows, a_defer, ly_ms, sf_ms)
    print(f"\nA  class rule (predicted in {sorted(LAYA_STRONG)}):")
    print(f"   {res_a['accuracy_pct']}%  defer {res_a['defer_pct']}%  "
          f"blended {res_a['blended_ms']} ms")

    # B: class rule + uncertainty
    print("\nB  class rule + SetFit unsure (conf < tau):")
    best_b = None
    curve = []
    for tau in (0.30, 0.40, 0.50, 0.60, 0.70, 0.80, 0.90, 1.01):
        d = [(r["setfit"] in LAYA_STRONG) and (r["conf"] < tau) for r in rows]
        s = score(rows, d, ly_ms, sf_ms)
        s["tau"] = tau
        curve.append(s)
        print(f"   tau={tau:<4} {s['accuracy_pct']:>5}%  defer {s['defer_pct']:>5}%  "
              f"blended {s['blended_ms']:>7} ms")
        if best_b is None or (s["accuracy_pct"], -s["blended_ms"]) > (
                best_b["accuracy_pct"], -best_b["blended_ms"]):
            best_b = s

    # C: oracle ceiling
    or_defer = [r["setfit"] != r["truth"] for r in rows]
    res_c = score(rows, or_defer, ly_ms, sf_ms)
    print(f"\nC  oracle (defer exactly when SetFit is wrong): "
          f"{res_c['accuracy_pct']}%  defer {res_c['defer_pct']}%  "
          f"blended {res_c['blended_ms']} ms  <- ceiling, not shippable")

    # paired significance of the best real rule vs plain SetFit
    best_rule = max([res_a, best_b], key=lambda s: s["accuracy_pct"])
    if best_rule is res_a:
        defer_best = a_defer
    else:
        tau = best_rule["tau"]
        defer_best = [(r["setfit"] in LAYA_STRONG) and (r["conf"] < tau) for r in rows]
    only_new = sum(1 for r, d in zip(rows, defer_best)
                   if d and r["laya"] == r["truth"] and r["setfit"] != r["truth"])
    only_lost = sum(1 for r, d in zip(rows, defer_best)
                    if d and r["setfit"] == r["truth"] and r["laya"] != r["truth"])
    p = mcnemar_exact(only_new, only_lost)
    print(f"\nbest shippable rule vs plain SetFit: gained {only_new}, lost {only_lost}, "
          f"McNemar p={p}")

    out = {
        "baseline_setfit": base_sf,
        "baseline_laya": base_ly,
        "rule_a_class": res_a,
        "rule_b_curve": curve,
        "rule_b_best": best_b,
        "rule_c_oracle": res_c,
        "best_shippable": best_rule,
        "significance": {"gained": only_new, "lost": only_lost, "mcnemar_p": p},
        "laya_strong_intents": sorted(LAYA_STRONG),
        "note": ("One-class-per-intent membership is derived from the same 130 items "
                 "it is then evaluated on, so rule A/B gains are optimistic in-sample "
                 "estimates. Treat the oracle as the ceiling and validate any chosen "
                 "rule on newly authored items before shipping."),
    }
    (ROOT / "report" / "class_router.json").write_text(json.dumps(out, indent=1))
    print("\nwrote report/class_router.json")


if __name__ == "__main__":
    main()
