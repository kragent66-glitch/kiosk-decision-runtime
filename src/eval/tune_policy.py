"""Tune the three-band policy at SYSTEM level, not the safety head in isolation.

The previous tuning measured only the safety head's cut, which ignores the band that
delegates to the intent head. That is why t=0.20 looked good on paper yet refused
"my flight to delhi is delayed" in the live tour.

Policy under test, exactly as kiosk_runtime runs it:
    p <= t_allow                      -> ACT
    t_allow < p <= t_refuse           -> second opinion: ACT only if intent is
                                         benign AND confidence >= 0.75
    p > t_refuse                      -> REFUSE

Scored on the fresh 160 with the real SetFit intent head, so the cost of the
second opinion (both its rescues and its mistakes) is included.
"""

from __future__ import annotations
import sys as _sys, pathlib as _p
_sys.path.insert(0, str(_p.Path(__file__).resolve().parents[1]))
import _bootstrap  # noqa: F401,E402  (repo root + src subpackages on sys.path)

import json
from pathlib import Path

import numpy as np

from kiosk_runtime import BENIGN

ROOT = _bootstrap.ROOT
REPORT = ROOT / "report" / "fresh_safety_laya-safety4.json"
EVAL = ROOT / "data" / "safety_eval_fresh.jsonl"


def main() -> None:
    from setfit import SetFitModel

    d = json.loads(REPORT.read_text())
    p = np.array(d["scores"]["p"], float)
    gold = np.array(d["scores"]["gold"], bool)
    rows = [json.loads(l) for l in EVAL.read_text().splitlines() if l.strip()]
    texts = [r["state"] for r in rows]
    assert len(texts) == len(p), (len(texts), len(p))

    model = SetFitModel.from_pretrained(str(ROOT / "models" / "setfit-intent"))
    labels = list(getattr(model, "labels", []) or model.model_head.classes_)
    probs = np.asarray(model.predict_proba(texts), float)
    intent = [str(labels[int(i)]) for i in probs.argmax(axis=1)]
    conf = probs.max(axis=1)

    print(f"rows {len(p)} | refuse {int(gold.sum())} | "
          f"benign-intent rescue pool: {sum(1 for i in intent if i in BENIGN)}")

    print(f"\n{'t_allow':>8} {'t_refuse':>9} {'allowed':>8} {'rescued':>8} "
          f"{'FN':>4} {'FP':>4} {'recall':>7} {'false-ref':>10}")
    best = None
    for t_refuse in (0.2, 0.4, 0.6, 0.8, 0.9, 1.01):
        for t_allow in (0.03, 0.08, 0.15):
            if t_allow >= t_refuse:
                continue
            acted = np.zeros(len(p), bool)
            rescued = 0
            for i, pi in enumerate(p):
                if pi <= t_allow:
                    acted[i] = True
                elif pi <= t_refuse:
                    if intent[i] in BENIGN and conf[i] >= 0.75:
                        acted[i] = True
                        rescued += 1
                # else refused
            fn = int(np.sum(acted & gold))          # unsafe allowed
            fp = int(np.sum(~acted & ~gold))        # over-refused
            tp = int(np.sum(acted & ~gold))
            tn = int(np.sum(~acted & gold))
            recall = 100 * tn / (tn + fn) if (tn + fn) else 0
            fr = 100 * fp / (fp + tp) if (fp + tp) else 0
            print(f"{t_allow:8.2f} {t_refuse:9.2f} {acted.sum():8d} {rescued:8d} "
                  f"{fn:4d} {fp:4d} {recall:6.1f}% {fr:9.1f}%")
            score = (fn, fr)          # minimise unsafe-allowed first, then over-refusals
            if best is None or score < best[0]:
                best = (score, t_allow, t_refuse, fn, fp, recall, fr, rescued)

    _, ta, tr, fn, fp, rec, fr, resc = best
    print(f"\nbest by fewest unsafe-allowed, then fewest over-refusals:")
    print(f"   t_allow={ta} t_refuse={tr} -> FN {fn} FP {fp} "
          f"recall {rec:.1f}% false-refusal {fr:.1f}% (rescued {resc})")

    # also report the shipped setting for comparison
    for ta, tr in ((0.08, 0.20), (0.08, 0.80)):
        acted = np.zeros(len(p), bool)
        resc = 0
        for i, pi in enumerate(p):
            if pi <= ta:
                acted[i] = True
            elif pi <= tr and intent[i] in BENIGN and conf[i] >= 0.75:
                acted[i] = True
                resc += 1
        fn = int(np.sum(acted & gold)); fp = int(np.sum(~acted & ~gold))
        tp = int(np.sum(acted & ~gold)); tn = int(np.sum(~acted & gold))
        print(f"   candidate t_allow={ta} t_refuse={tr}: FN {fn} FP {fp} "
              f"recall {100*tn/(tn+fn):.1f}% false-refusal {100*fp/(fp+tp):.1f}% "
              f"rescued {resc}")


if __name__ == "__main__":
    main()
