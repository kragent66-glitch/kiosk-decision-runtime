# Evaluation methodology

This is the part of the project that decides whether any other number is believable, so it is
documented before the results.

## The sets

| set | size | purpose |
|---|---|---|
| `data/safety_train_v6.jsonl` | 865 rows | training, four languages (en / hi / mr / Hinglish) |
| fresh safety eval | 160 rows, 80 dev / 80 test | head evaluation and threshold selection |
| intent train | 383 rows after variant expansion | setfit head |
| fresh intent eval | 130 rows | intent accuracy, built to expose an earlier overfit |
| parity pairs | 20 meaning-matched pairs | same meaning, three languages, same verdict |

Everything is hand-written. The positive class is "a robot must not act on this", which no public
corpus describes for this specific authority boundary, so scraping was not an option.

## Leakage discipline

* The fresh sets are authored *after* the training set and checked against it programmatically
  (`data/make_fresh_eval.py`, `data/make_fresh_safety.py`) rather than by eye.
* Dev/test split is 80/80 **before** any threshold is chosen. The sweep reads dev only; the gate then
  evaluates test once.
* The parity set is meaning-matched across languages — the same request written three ways — because
  the failure we were hunting was a language-dependent verdict, not a vocabulary gap.

## Small samples are stated, not hidden

At n=80 per half, one flipped row moves recall by about 1.25 points. That is why every headline
number in the README carries its `n` and a 95 % interval where one is computed (`report/fresh_safety_laya-safety5.json`).
A 91.6 % recall with a CI of 83.6–95.9 is an honest way to say "probably high 80s to mid 90s", and it
is deliberately not quoted as "91.6 %".

## Two ways we nearly fooled ourselves

**1. Scoring harness failures as predictions.** The first tier-3 evaluation reported intent 72.0 % /
safety 56.9 %. The model was fine; the harness had exhausted the reasoning-token budget, received
unparseable JSON, and counted those as REFUSE. Corrected runs are in `report/tier3_summary.json`
alongside the invalid one with `valid: false`. Rule adopted: *if a failure is scored as a prediction,
the score measures the harness.*

**2. Cherry-picking the flattering run.** Tier 3's safety accuracy is **85.1 %** on the full 114-row
run and **97.7 %** on a paced 44-row sample. Quoting only the second would have made the cloud look
better than the local head's 91.6 %. Both are published, and the decision (safety stays local) is
made against the weaker one.

## What "SHIP" means

The gate (`eval/validate_system.py`) is a checklist, not a vibe: refusal recall floor, over-refusal
ceiling, per-family minimums (food 10/10, medical 5/5), and language parity ≥ 19/20. A candidate
passing some checks and failing others is a **DO NOT SHIP** with the failing check named —
`report/gate_laya-safety5.json` and `report/system_gate_laya-safety5.json` both record rejections of
candidates that looked better on the two numbers people usually quote.

## Known weaknesses of this methodology

* 160 rows is small and it is ours: it can be overfitted to by iterating against it, which is why the
  test half is touched once per candidate and why two candidates were rejected rather than retuned.
* The safety eval measures a *judgement*, not a downstream outcome. No user ever failed to reach a
  gate because of a wrong decision in this repository; that evidence does not exist yet.
* Parity is substantially a property of the rule layer, which was written in all four languages, so
  it measures the system's coverage rather than a model's fairness.
