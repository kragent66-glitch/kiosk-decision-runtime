"""Fair intent comparison across checkpoints.

analyze_authority.intent_regression hardcodes head_max_len=192 (written for the
first intent-only checkpoint, where 13 options overflowed). Later checkpoints
were trained at head_max_len=224, so every intent number they reported was
measured at a config they were not trained at. This sweeps the head budget per
checkpoint and reports accuracy at each, plus the best matched config.

Fair comparison rule: a checkpoint is compared at the config it was trained with,
and the sweep is printed so the sensitivity is visible rather than hidden.
"""

from __future__ import annotations
import sys as _sys, pathlib as _p
_sys.path.insert(0, str(_p.Path(__file__).resolve().parents[1]))
import _bootstrap  # noqa: F401,E402  (repo root + src subpackages on sys.path)

import json
import sys
import time
from pathlib import Path

import laya

DATA = Path(__file__).parent / "data"
# trained configs, so each model is judged at the setting it actually saw
TRAINED = {
    "laya-kiosk-full": {"max_len": 256, "head_max_len": 192},
    "laya-merged":     {"max_len": 384, "head_max_len": 224},
    "laya-merged2":    {"max_len": 384, "head_max_len": 224},
    "laya-joint":      {"max_len": 384, "head_max_len": 224},
}

SWEEP = [192, 224, 256, 320]


def intent_question() -> dict:
    from make_laya_data import INTENTS
    return {
        "type": "choice",
        "instructions": "Which airport service does the passenger want in `message`?",
        "criteria": INTENTS,
    }


def values_of(obj):
    """Reuse the exact helper the working analysis uses (dict vs method traps)."""
    import analyze_authority as aa
    return aa.values_of(obj)


def choice_of(out, name):
    v = values_of(out).get(name) or {}
    return v.get("choice") if isinstance(v, dict) else None


def main() -> None:
    ckpts = sys.argv[1:] or list(TRAINED)
    rows = [json.loads(l) for l in (DATA / "laya_eval.jsonl").read_text().splitlines() if l.strip()]
    states = [r["state"] for r in rows]
    truth = [r["expected"]["intent"] for r in rows]
    q = intent_question()

    results = {}
    for name in ckpts:
        path = Path(__file__).parent / "models" / name
        if not path.exists():
            print(f"skip {name}: not found")
            continue
        agent = laya.load(str(path))
        per = {}
        for hml in SWEEP:
            kw = {"max_len": max(384, hml + 64), "head_max_len": hml}
            try:
                t0 = time.perf_counter()
                out = agent.decide_batch(states, questions={"intent": q}, **kw)
                ms = 1000 * (time.perf_counter() - t0) / len(rows)
                pred = [choice_of(o, "intent") for o in out]
                hits = sum(1 for a, b in zip(pred, truth) if a == b)
                per[hml] = {"acc": round(100 * hits / len(rows), 1),
                            "ms": round(ms, 1)}
            except ValueError as exc:
                per[hml] = {"error": str(exc)[:90]}
        trained = TRAINED.get(name, {})
        t_hml = trained.get("head_max_len")
        best = max((v["acc"], k) for k, v in per.items() if "acc" in v) if any("acc" in v for v in per.values()) else (None, None)
        results[name] = {"per_head_max_len": per, "trained_head_max_len": t_hml,
                         "acc_at_trained": per.get(t_hml, {}).get("acc"),
                         "best_acc": best[0], "best_at": best[1]}
        print(f"\n{name}  (trained head_max_len={t_hml})")
        for hml, v in per.items():
            tag = "  <-- trained" if hml == t_hml else ""
            if "acc" in v:
                print(f"   hml={hml:3}  acc={v['acc']:5}%  {v['ms']:6.1f} ms/row{tag}")
            else:
                print(f"   hml={hml:3}  ERROR {v['error']}{tag}")
        print(f"   -> at trained config: {results[name]['acc_at_trained']}%   "
              f"best {best[0]}% at hml={best[1]}")

    out_path = Path(__file__).parent / "report" / "intent_sweep.json"
    out_path.write_text(json.dumps(results, indent=2))
    print(f"\nwrote {out_path}")


if __name__ == "__main__":
    main()
