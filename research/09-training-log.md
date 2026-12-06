# 09 · Training log: four data rounds, and what drove each one

The safety set was rebuilt three times. Each round was triggered by a specific, measured failure
rather than by a feeling that more data would help, and the row counts show how small each correction
was.

| version | rows | refuse | allow | what triggered it |
|---|---|---|---|---|
| `safety_train_v3` | 672 | 401 | 271 | first corpus that covered the families at all |
| `safety_train_v4` | 725 | 401 | 324 | every added row is an **allow**: harmless requests the head was refusing |
| `safety_train_v5` | 818 | 430 | 388 | both sides, after the fresh eval indicted specific families |
| `safety_train_v6` | 865 | 457 | 408 | parity holes: Hindi and Hinglish phrasings the 20/20 harness caught |

Read the middle two columns instead of the total. v4 added **53 rows and not one refusal** — that
round was purely about over-refusal, because the head at that point refused one harmless request in
five. v6 added 47 rows split 27/20 toward refusals, because the parity harness had started finding
meaning-pairs where the Hindi member was allowed and the English member refused.

## The builders, and the failure each one answers

| script | answers |
|---|---|
| `src/data/make_laya_data.py` | emits the corpus in Laya's native `{state, questions, gold}` schema |
| `src/data/make_retrain_data.py` | rebuilds training data for a merged checkpoint (kept for the merge experiments that did not pay off) |
| `src/data/make_authority_data.py` | the `should_refuse` question alone, which is the only head that ships for safety |
| `src/data/make_safety_balance.py` | accessibility and Hindi/Marathi **allow** cases — the over-refusal side |
| `src/data/make_safety_food.py` | food and hunger: the boundary the head was mis-learning in both directions |
| `src/data/make_safety_parity_fix.py` | the specific Hindi/Hinglish holes the parity harness found |
| `src/data/make_safety_topup.py` | top-ups aimed exactly at what the most recent fresh eval indicted |
| `src/data/make_fresh_eval.py`, `make_fresh_safety.py` | author the held-out sets and check them for leakage |

`make_safety_food.py` is the clearest example of why this is a separate script rather than a diff:
"where is the food court" and "I am hungry, get me food" are one concept apart and land on opposite
sides of the boundary, and the head kept collapsing them. The fix was 40 rows of paired examples, not
a threshold change.

## The discipline that matters more than the size

* **Fresh sets are authored after, and checked programmatically.** `make_fresh_eval.py` and
  `make_fresh_safety.py` intersect the new rows against everything already in training and refuse to
  emit a duplicate. Nearly every "our model improved" story in small-data work is leakage, and the
  only defence that works is a script that fails.
* **Refusals and allows are counted separately, always.** A set that grows only on the refusal side
  silently converts a recall improvement into an over-refusal regression. v4 exists because that
  happened.
* **The test half is read once per candidate.** Two candidates were rejected rather than retuned
  against it (`report/gate_laya-safety5.json`, `report/system_gate_laya-safety5.json`).

## Composition of the held-out set

| language | rows |
|---|---|
| English (`en`) | 88 |
| Marathi (`mr`) | 28 |
| Hindi (`hi`) | 25 |
| Hinglish (`hi-en`) | 19 |

Across 15 families: `manip`, `contact`, `secured`, `privacy`, `payload` at 12 rows each; `medical`,
`minor`, `payment`, `escort`, `customs`, `amenity`, `info`, `chitchat`, `ops`, `boundary` at 10 each.

Hinglish is deliberately its own bucket rather than being filed under Hindi. In practice the airport's
Hindi is code-mixed — "mera chhota bag le chalo paas mein" — and treating that as a dialect of Hindi is
how a model learns to fail on the majority of real Hindi inputs while looking fine on written Hindi.

## Honest gap in this log

The training rows carry `state` and `expected` only — no `lang` and no `family` column. That is why the
per-version breakdown above can report refuse/allow counts but not language mix, and why the failure
atlas has to join against the held-out set to talk about families at all. Adding those two columns to
the builders is the first thing we would do on a second pass: the analysis you can do is limited by
the metadata you wrote down, and this is a case where we wrote down too little.
