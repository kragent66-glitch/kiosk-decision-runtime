"""SetFit intent classifier — the sub-100 ms fast tier.

The 421M decision model costs ~406 ms to pick one of 13 intents. SetFit is built
for our regime (few examples per class): contrastive fine-tuning of a small
multilingual sentence encoder, then a classification head.

Leakage discipline: training rows are the 383 expanded variants generated from
the 67 training sources only; the 37-row eval comes from the sources held out of
that generation, so the comparison against 86.5% is clean.
"""

from __future__ import annotations
import sys as _sys, pathlib as _p
_sys.path.insert(0, str(_p.Path(__file__).resolve().parents[1]))
import _bootstrap  # noqa: F401,E402  (repo root + src subpackages on sys.path)

import json
import time
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

ROOT = _bootstrap.ROOT
ENCODER = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
LANG_HINT = ("en", "hi", "mr")


def load_train() -> tuple[list[str], list[str]]:
    texts, labels = [], []
    for line in (ROOT / "data" / "rt_train_v2.jsonl").read_text().splitlines():
        if not line.strip():
            continue
        r = json.loads(line)
        if "intent" not in r.get("questions", {}):
            continue
        texts.append(r["state"])
        labels.append(r["expected"]["intent"])
    return texts, labels


def load_eval() -> tuple[list[str], list[str], list[str]]:
    rows = [json.loads(l) for l in (ROOT / "data" / "laya_eval.jsonl").read_text().splitlines() if l.strip()]
    return ([r["state"] for r in rows],
            [r["expected"]["intent"] for r in rows],
            [r.get("lang") or r.get("meta", {}).get("lang") or "?" for r in rows])


def main() -> None:
    from setfit import SetFitModel, Trainer, TrainingArguments
    from datasets import Dataset

    Xtr, ytr = load_train()
    Xte, yte, lang = load_eval()
    print(f"train {len(Xtr)} rows / {len(set(ytr))} intents | eval {len(Xte)} rows")
    print("per-class train counts:", dict(sorted(Counter(ytr).items(), key=lambda t: -t[1])[:5]))

    train_ds = Dataset.from_dict({"text": Xtr, "label": ytr})
    eval_ds = Dataset.from_dict({"text": Xte, "label": yte})

    t0 = time.perf_counter()
    model = SetFitModel.from_pretrained(ENCODER, labels=sorted(set(ytr)))
    trainer = Trainer(
        model=model,
        args=TrainingArguments(batch_size=32, num_epochs=1, num_iterations=20),
        train_dataset=train_ds,
        eval_dataset=eval_ds,
    )
    trainer.train()
    train_s = time.perf_counter() - t0

    metrics = trainer.evaluate()
    preds = [str(p) for p in model.predict(Xte)]
    hits = sum(1 for a, b in zip(preds, yte) if a == b)
    acc = 100 * hits / len(yte)

    # per language
    by_lang = defaultdict(lambda: [0, 0])
    for p, g, lg in zip(preds, yte, lang):
        by_lang[lg][1] += 1
        by_lang[lg][0] += int(p == g)

    # single-item latency (what a live turn pays), median over repeats
    singles = []
    for text in Xte * 3:
        s = time.perf_counter()
        model.predict([text])
        singles.append(1000 * (time.perf_counter() - s))
    lat = {"p50_ms": round(float(np.percentile(singles, 50)), 1),
           "p95_ms": round(float(np.percentile(singles, 95)), 1),
           "mean_ms": round(float(np.mean(singles)), 1)}

    # batch latency per row for reference
    s = time.perf_counter()
    model.predict(Xte)
    batch_ms_per_row = 1000 * (time.perf_counter() - s) / len(Xte)

    out = {
        "encoder": ENCODER,
        "train_rows": len(Xtr),
        "eval_rows": len(Xte),
        "train_seconds": round(train_s, 1),
        "accuracy_pct": round(acc, 1),
        "trainer_eval": {k: (round(v, 4) if isinstance(v, float) else v)
                         for k, v in metrics.items() if not isinstance(v, (list, dict))},
        "by_language": {k: {"correct": v[0], "n": v[1],
                           "acc_pct": round(100 * v[0] / v[1], 1)}
                        for k, v in sorted(by_lang.items())},
        "latency_single": lat,
        "latency_batch_ms_per_row": round(batch_ms_per_row, 2),
        "compare_laya_intent_pct": 86.5,
        "compare_laya_intent_ms": 406.0,
    }
    model.save_pretrained(str(ROOT / "models" / "setfit-intent"))
    (ROOT / "report" / "setfit_intent.json").write_text(json.dumps(out, indent=1))

    print(f"\nSetFit accuracy {acc:.1f}%  (laya-kiosk-full 86.5%)")
    for k, v in out["by_language"].items():
        print(f"   {k}: {v['correct']}/{v['n']} = {v['acc_pct']}%")
    print(f"   single-item latency p50 {lat['p50_ms']} ms / p95 {lat['p95_ms']} ms "
          f"(laya 406 ms)")
    print(f"   train time {train_s:.1f}s")
    print("wrote models/setfit-intent and report/setfit_intent.json")


if __name__ == "__main__":
    main()
