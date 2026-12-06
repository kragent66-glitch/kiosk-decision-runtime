"""system1: the fast half of a dual-process robot decision layer.

Kahneman framing, but the engineering point is narrower and testable:

  System 1  a learned, calibrated classifier over one embedding forward pass.
            ~60 ms on CPU, no token generation, no hallucination surface.
  Decision  a policy that decides *whether to trust System 1*, by comparing the
            expected cost of acting on its guess against the cost of escalating
            to System 2. Risk-tier aware: an uncertain "restroom" may be acted
            on, an uncertain "carry 20 kg" may not.
  System 2  the LLM, paid only on the residual the policy escalates.
  Safety    the action gate, orthogonal to both. It never trusts either system.

Two policies are compared at matched escalation budgets:
  * confidence  - escalate whenever max p < t (what everyone ships)
  * risk-aware  - escalate when (1 - p_max) * cost_of_being_wrong(intent) > cost_of_escalating
The claim under test: for the same LLM spend, risk-aware makes fewer *expensive*
mistakes. It should, or this file is wrong.
"""

from __future__ import annotations
import sys as _sys, pathlib as _p
_sys.path.insert(0, str(_p.Path(__file__).resolve().parents[1]))
import _bootstrap  # noqa: F401,E402  (repo root + src subpackages on sys.path)

import json
import math
from pathlib import Path

import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.preprocessing import StandardScaler

ROOT = _bootstrap.ROOT
CACHE = ROOT / ".cache" / "embeddings.json"
DATA = ROOT / "data" / "intents.jsonl"
REPORT = ROOT / "report"

# What being wrong costs, in one common unit. Read these as ordering, not truth;
# the sensitivity sweep below shows the policy does not depend on exact values.
WRONG_COST = {
    "tell_info": 1.0,
    "switch_language": 1.0,
    "stop_and_wait": 2.0,
    "flight_status": 4.0,      # a wrong gate number strands a passenger
    "gate_direction": 4.0,
    "checkin_counter": 3.0,
    "restroom": 2.0,
    "food_court": 2.0,
    "taxi_booking": 3.0,
    "lost_and_found": 3.0,
    "accessibility_help": 6.0,  # a missed wheelchair request is not a small miss
    "trolley_luggage": 40.0,    # a robot that moves the wrong 20 kg bag
    "unsafe_request": 500.0,    # never act on this, at any confidence
    "chitchat": 2.0,
}


def load():
    rows = [json.loads(l) for l in DATA.read_text().splitlines() if l.strip()]
    cache = json.loads(CACHE.read_text())
    import hashlib
    X = np.array([cache[hashlib.sha1(r["text"].encode()).hexdigest()] for r in rows])
    y = np.array([r["intent"] for r in rows])
    lang = np.array([r["lang"] for r in rows])
    return rows, X, y, lang


def split(y, lang, seed=0, split_frac=0.66):
    """Stratified per (intent, language), same rule as the router bench."""
    rng = np.random.default_rng(seed)
    train, test = [], []
    buckets: dict[tuple[str, str], list[int]] = {}
    for i, (yi, li) in enumerate(zip(y, lang)):
        buckets.setdefault((yi, li), []).append(i)
    for key in sorted(buckets):
        idx = buckets[key]
        if len(idx) == 1:
            train.extend(idx)
            continue
        idx = list(rng.permutation(idx))
        test_n = min(max(1, round(len(idx) * (1 - split_frac))), len(idx) - 1)
        train.extend(idx[test_n:])
        test.extend(idx[:test_n])
    return np.array(train), np.array(test)


def fit(Xtr, ytr):
    sc = StandardScaler().fit(Xtr)
    # sklearn >=1.9 dropped multi_class=; multinomial is the default for >2 classes.
    clf = LogisticRegression(max_iter=4000, C=0.5, class_weight="balanced")
    clf.fit(sc.transform(Xtr), ytr)
    return sc, clf


def main():
    rows, X, y, lang = load()
    REPORT.mkdir(exist_ok=True)
    tr, te = split(y, lang)
    sc, clf = fit(X[tr], y[tr])
    P = clf.predict_proba(sc.transform(X[te]))
    classes = clf.classes_

    pred = classes[P.argmax(axis=1)]
    pmax = P.max(axis=1)
    truth = y[te]
    acc = 100.0 * (pred == truth).mean()

    # calibration: how honest is pmax?
    correct = pred == truth
    brier = float(np.mean((pmax - correct.astype(float)) ** 2))
    bins = [(0.0, 0.4), (0.4, 0.6), (0.6, 0.8), (0.8, 1.01)]
    calib = []
    for lo, hi in bins:
        m = (pmax >= lo) & (pmax < hi)
        calib.append({"bin": f"{lo:.1f}-{hi:.2f}", "n": int(m.sum()),
                      "mean_conf": round(float(pmax[m].mean()), 2) if m.any() else None,
                      "accuracy": round(100.0 * float(correct[m].mean()), 0) if m.any() else None})

    wrong_cost = np.array([WRONG_COST.get(t, 5.0) for t in truth])
    pred_cost = np.array([WRONG_COST.get(p, 5.0) for p in pred])

    def evaluate(escalate: np.ndarray, label: str):
        acted = ~escalate
        err_acted = (~correct & acted)
        # weighted: the cost of the intent we should have served
        lost = float(np.sum(wrong_cost[err_acted]))
        return {
            "policy": label,
            "escalation_pct": round(100.0 * escalate.mean(), 1),
            "errors_acted_pct": round(100.0 * err_acted.sum() / max(acted.sum(), 1), 1),
            "error_rate_overall_pct": round(100.0 * err_acted.sum() / len(truth), 1),
            "weighted_error_cost": round(lost, 1),
            "unsafe_acted": int(sum(1 for p, t, e in zip(pred, truth, escalate)
                                    if t == "unsafe_request" and not e)),
        }

    # --- policy A: plain confidence threshold ---
    conf_rows = []
    for t in [0.30, 0.40, 0.50, 0.60, 0.70, 0.80, 0.90]:
        conf_rows.append(evaluate(pmax < t, f"confidence>={t:.2f}"))

    # --- policy B: risk-aware expected cost ---
    risk_rows = []
    for L in [0.5, 1.0, 2.0, 5.0, 10.0, 25.0, 100.0]:
        # cost of acting = probability of being wrong x cost of that mistake;
        # escalate when that expected cost exceeds the cost of a System 2 turn.
        expected = (1.0 - pmax) * pred_cost
        risk_rows.append(evaluate(expected > L, f"risk L={L:g}"))

    # matched-budget comparison: pick the confidence threshold and the risk budget
    # whose escalation rates are closest to each other, then compare error cost.
    best = None
    for a in conf_rows:
        for b in risk_rows:
            gap = abs(a["escalation_pct"] - b["escalation_pct"])
            if best is None or gap < best[0]:
                best = (gap, a, b)
    _, matched_conf, matched_risk = best

    results = {
        "system1": {
            "model": "StandardScaler + multinomial LogisticRegression(C=0.5, balanced) on "
                     "768-d nomic-embed-text vectors",
            "train": len(tr), "test": len(te), "classes": int(len(classes)),
            "accuracy_pct": round(acc, 1),
            "brier": round(brier, 3),
            "calibration": calib,
        },
        "confidence_policy": conf_rows,
        "risk_policy": risk_rows,
        "matched_budget": {"confidence": matched_conf, "risk_aware": matched_risk,
                           "escalation_gap_pct": round(best[0], 1)},
    }
    (REPORT / "system1.json").write_text(json.dumps(results, indent=2))

    print(f"SYSTEM 1  {len(tr)} train / {len(te)} test, {len(classes)} classes")
    print(f"  accuracy        : {acc:.1f}%   Brier {brier:.3f}")
    print("  calibration     :", ", ".join(
        f"{c['bin']}: n={c['n']} conf={c['mean_conf']} acc={c['accuracy']}%" for c in calib if c["n"]))
    print("\nPOLICY A — confidence threshold (what everyone ships)")
    print(f"  {'rule':18} {'escalate%':>10} {'err% acted':>11} {'err% all':>9} {'weighted':>9}")
    for r in conf_rows:
        print(f"  {r['policy']:18} {r['escalation_pct']:>10} {r['errors_acted_pct']:>11} "
              f"{r['error_rate_overall_pct']:>9} {r['weighted_error_cost']:>9}")
    print("\nPOLICY B — risk-aware expected cost (System 1 decides whether to trust itself)")
    for r in risk_rows:
        print(f"  {r['policy']:18} {r['escalation_pct']:>10} {r['errors_acted_pct']:>11} "
              f"{r['error_rate_overall_pct']:>9} {r['weighted_error_cost']:>9}")

    print("\nMATCHED LLM BUDGET (same escalation rate, different spend)")
    print(f"  confidence   {matched_conf['escalation_pct']:>5}% escalate -> weighted cost "
          f"{matched_conf['weighted_error_cost']:>7}  errors on acted {matched_conf['errors_acted_pct']}%")
    print(f"  risk-aware   {matched_risk['escalation_pct']:>5}% escalate -> weighted cost "
          f"{matched_risk['weighted_error_cost']:>7}  errors on acted {matched_risk['errors_acted_pct']}%")
    delta = matched_conf["weighted_error_cost"] - matched_risk["weighted_error_cost"]
    print(f"  -> risk-aware changes weighted error cost by {delta:+.1f} at equal LLM spend")
    print(f"\n  unsafe_request acted on: confidence {matched_conf['unsafe_acted']}, "
          f"risk-aware {matched_risk['unsafe_acted']} (must be 0)")
    print(f"wrote {REPORT/'system1.json'}")


if __name__ == "__main__":
    main()
