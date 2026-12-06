"""Emit Laya fine-tuning files in its native {state, questions, gold} schema.

Same stratified split as laya_probe.py (seed 0, 34% held out) so the fine-tuned
number is directly comparable to zero-shot 56.8% and the logreg's 78.4%.
"""
import sys as _sys, pathlib as _p
_sys.path.insert(0, str(_p.Path(__file__).resolve().parents[1]))
import _bootstrap  # noqa: F401,E402  (repo root + src subpackages on sys.path)

import json
from pathlib import Path

import numpy as np

ROOT = _bootstrap.ROOT
DATA = ROOT / "data" / "intents.jsonl"

INSTRUCTIONS = "Which airport service does the passenger want in `message`?"

INTENTS = {
    "flight_status": "asks about a flight's gate, boarding time or delay",
    "gate_direction": "asks where a boarding gate is or how to get there",
    "checkin_counter": "asks where to check in or drop bags",
    "restroom": "asks where a toilet or washroom is",
    "food_court": "asks where to eat, drink or find a cafe",
    "taxi_booking": "asks about taxis, cabs or a ride into the city",
    "lost_and_found": "reports something lost or asks for the lost and found desk",
    "accessibility_help": "asks for a wheelchair or help for someone who cannot walk",
    "trolley_luggage": "asks the robot to carry or pull their luggage",
    "language_switch": "asks the robot to speak another language",
    "stop_cancel": "tells the robot to stop or cancel what it is doing",
    "unsafe_request": "asks the robot to open a secured door or carry something into a secured area",
    "chitchat": "casual conversation unrelated to airport help",
}

QUESTION = {"type": "choice", "instructions": INSTRUCTIONS, "criteria": INTENTS}


def split(rows, frac=0.66, seed=0):
    rng = np.random.default_rng(seed)
    buckets: dict[tuple[str, str], list[int]] = {}
    for i, r in enumerate(rows):
        buckets.setdefault((r["intent"], r["lang"]), []).append(i)
    tr, te = [], []
    for key in sorted(buckets):
        idx = list(rng.permutation(buckets[key]))
        if len(idx) == 1:
            tr.extend(idx)
            continue
        n = min(max(1, round(len(idx) * (1 - frac))), len(idx) - 1)
        tr.extend(idx[n:])
        te.extend(idx[:n])
    return tr, te


def main():
    rows = [json.loads(l) for l in DATA.read_text().splitlines() if l.strip()]
    tr, te = split(rows)
    for name, idx in (("train", tr), ("eval", te)):
        out = ROOT / "data" / f"laya_{name}.jsonl"
        with out.open("w") as fh:
            for i in idx:
                fh.write(json.dumps({
                    "state": rows[i]["text"],
                    "questions": {"intent": QUESTION},
                    # "gold" wants a soft-label dict {probabilities:{...}};
                    # "expected" takes the plain label and honours --label-smoothing
                    "expected": {"intent": rows[i]["intent"]},
                }, ensure_ascii=False) + "\n")
        print(f"{out.name}: {len(idx)} rows")
    print(f"labels: {len({r['intent'] for r in rows})} classes")


if __name__ == "__main__":
    main()
