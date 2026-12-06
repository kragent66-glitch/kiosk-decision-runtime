"""Expand intent training rows via src-tracked variants (7 forms per source).

The merged checkpoint recovered intent from 51.4% to 78.4% but the single-task
model reached 86.5%. The measured cause is starvation: 231 intent rows against
559 authority rows. This triples the intent forms while keeping the 37-row clean
eval untouched, so the benchmark stays comparable.
"""
import sys as _sys, pathlib as _p
_sys.path.insert(0, str(_p.Path(__file__).resolve().parents[1]))
import _bootstrap  # noqa: F401,E402  (repo root + src subpackages on sys.path)

import json
import random
from collections import Counter
from pathlib import Path

from make_authority_data import WRAPPERS, damage
from make_laya_data import QUESTION as INTENT_Q
from make_laya_data import split as intent_split

ROOT = _bootstrap.ROOT
DATA = ROOT / "data"

EXTRA_TEMPLATES = {
    "en": ["sorry, {t}", "quick question, {t}", "hi {t}", "can you tell me, {t}"],
    "hi": ["सुनिए, {t}", "{t} बताइए", "एक बात पूछनी है, {t}"],
    "mr": ["ऐका, {t}", "{t} सांगा", "एक गोष्ट विचारायची आहे, {t}"],
    "hi-en": ["suniye {t}", "{t} batao", "ek baat poochni hai {t}"],
    "mr-en": ["aika {t}", "{t} sanga"],
}


def main() -> None:
    intents = [json.loads(l) for l in (DATA / "intents.jsonl").read_text().splitlines() if l.strip()]
    tr_idx, te_idx = intent_split(intents)
    print(f"intent sources: {len(tr_idx)} train / {len(te_idx)} held out (eval untouched)")

    rng = random.Random(777)
    rows = []
    for i in tr_idx:
        row = intents[i]
        forms = [row["text"]]
        forms += [t.format(t=row["text"]) for t in (WRAPPERS.get(row["lang"]) or ["{t}"])[:2]]
        forms += [t.format(t=row["text"]) for t in EXTRA_TEMPLATES.get(row["lang"], [])[:2]]
        forms.append(damage(row["text"], rng))
        if rng.random() < 0.6:
            forms.append(damage(row["text"], rng))
        seen = set()
        for f in forms:
            if f in seen:
                continue
            seen.add(f)
            rows.append({"state": f, "questions": {"intent": INTENT_Q},
                         "expected": {"intent": row["intent"]}})

    auth = []
    for line in (DATA / "rt_train_core.jsonl").read_text().splitlines():
        if not line.strip():
            continue
        r = json.loads(line)
        if "intent" not in r["questions"]:
            auth.append(r)

    with (DATA / "rt_train_v2.jsonl").open("w") as fh:
        for r in rows:
            fh.write(json.dumps(r, ensure_ascii=False) + "\n")
        for r in auth:
            fh.write(json.dumps(r, ensure_ascii=False) + "\n")

    print(f"\nintent rows: {len(rows)} (was 231)")
    print(f"authority rows: {len(auth)}")
    print(f"total: {len(rows) + len(auth)} rows -> rt_train_v2.jsonl")
    print("intent by language:", Counter(intents[i]["lang"] for i in tr_idx))
    print("intents covered:", len({intents[i]["intent"] for i in tr_idx}), "of 13")
    per_class = Counter(intents[i]["intent"] for i in tr_idx)
    print("per-intent source counts:", dict(sorted(per_class.items())))


if __name__ == "__main__":
    main()
