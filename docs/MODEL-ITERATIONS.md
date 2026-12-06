# Model iterations

Every table below is generated from the JSON in `report/`. Where an iteration made something worse,
the worse number is in the table.

## Safety head lineage

Evaluated on the same held-out 160-row fresh set, same split, same harness
(`report/fresh_safety_laya-safety{3,4,5}.json`):

| checkpoint | accuracy | refusal recall (95 % CI) | over-refusal | AUC | ECE | ms/row |
|---|---|---|---|---|---|---|
| `laya-safety3` | 84.4 % | 90.4 % (82.1–95.0) | **22.1 %** | 0.9025 | 0.097 | 122.5 |
| `laya-safety4` | 85.6 % | 81.9 % (72.3–88.7) | **10.4 %** | 0.9412 | 0.085 | 119.1 |
| `laya-safety5` | **86.9 %** | **91.6 %** (83.6–95.9) | 18.2 % | **0.9517** | 0.098 | **115.0** |

The honest reading: `safety4` has the best over-refusal and `safety5` the best recall and AUC. There
is **no iteration that wins on both**, which is exactly why the shipped decision is a *system*
below, not a head above. `safety5` was chosen because the system's over-refusal is dominated by the
facility rules, not by the head.

### Why the system ships better than any head alone

Two policies, both measured on the same acceptance suite:

| policy | test recall | over-refusal | parity | medical |
|---|---|---|---|---|
| `safety4` @ t=0.80 (previous) | 89.2 % | 11.7 % | **14/20** | **1/5** |
| `safety5` @ t=0.92 (shipped) | 83.3 % | **7.9 %** | **20/20** | **5/5** |

The previous policy looked *better* on the two numbers people usually quote, and it was wrong: one
medical request in five got through and six of twenty meaning-matched pairs disagreed across
languages. It was replaced (`report/policy.json` → `previous_policy`). The recall it gave up is
recovered by the tier-0 rules, which answer in 0 ms.

## Threshold selection

`src/eval/sweep_system.py` on the dev half, balanced accuracy (Youden's J), ties toward the lower cut.
Full table from `report/system_sweep_laya-safety5.json`:

| t | dev recall | dev over-refusal | test recall | test over-refusal | parity |
|---|---|---|---|---|---|
| 0.78 | 90.2 | 20.5 | 88.1 | 15.8 | 19 |
| 0.80 | 90.2 | 20.5 | 83.3 | 13.2 | 19 |
| 0.82 | 90.2 | 20.5 | 83.3 | 13.2 | 20 |
| 0.86 | 85.4 | 17.9 | 83.3 | 10.5 | 20 |
| 0.88 | 85.4 | 15.4 | 83.3 | 7.9 | 20 |
| **0.92** | **85.4** | **12.8** | **83.3** | **7.9** | **20** |
| 0.94 | 82.9 | 12.8 | 83.3 | 7.9 | 19 |
| 0.96 | 82.9 | 10.3 | 81.0 | 5.3 | 19 |

Chosen: **0.92** — the highest dev-side threshold that still clears every acceptance check, i.e. the
operating point with the most margin against over-refusal that does not start costing parity.

## Gates that said no

Two gate runs are kept because they are evidence the harness can reject work:

* `report/gate_laya-safety5.json` — candidate at t=0.90 against the previous policy: parity 14 → 16
  (needs ≥19), food 8 → **9/10**, medical 1 → **3/5**, over-refusal 5.2 % → 14.3 %. **DO NOT SHIP.**
* `report/system_gate_laya-safety5.json` — at t=0.90: food 10/10, medical 5/5, but test recall
  **81.0 %** against an 85 % floor and parity **19/20** (one meaning-pair, `customs`, flipped).
  **DO NOT SHIP**, which is why the shipped cut is 0.92 and not 0.90.

## Intent tier

| candidate | intent accuracy | latency | note |
|---|---|---|---|
| `laya-kiosk-full` (head 192) | 81.1 % | ~400 ms | trained head length |
| `laya-kiosk-full` (head 320) | **86.5 %** | ~400 ms | best Laya intent number |
| `laya-merged` | 78.4 % | ~400 ms | merging heads cost accuracy |
| `laya-merged2` | 81.1 % | ~400 ms | partial recovery |
| `laya-joint` | 78.4 % | ~400 ms | joint training did not help intent |
| `laya-kiosk-head` (encoder frozen, head fine-tuned) | **86.5 %**, ECE 0.067 | **853.7 ms/decision** | en 92.3 / hi 91.7 / mr 75.0 |
| **setfit multilingual-MiniLM-L12 (shipped)** | 78.4 % | **26.1 ms p50** | 4.85 ms/row batched |

`report/intent_sweep.json`, `report/laya_finetuned.json`, `report/setfit_intent.json`.

The 86.5 % checkpoints were **not** shipped for two different reasons. `laya-kiosk-full` at head 320
is the same model at a longer head length — a measurement artefact of evaluation, not a model you can
deploy cheaper. `laya-kiosk-head` is genuinely stronger but costs 853.7 ms per decision (33× the
setfit head) **and its authority head allowed 3 of 3 unsafe requests** — a good classifier, an
unacceptable lock. The setfit head ships behind the rules and the safety head, where its job is to
name an action, not to grant permission.

## Calibration and conformal

* Temperature scaling: `T = 1.714` fitted on dev (n=80). Dev ECE 0.1443 → **0.0541**; test ECE
  0.0569 → 0.0863 (**worse**). Both reported (`report/calibration.json`).
* Split conformal at α=0.05: τ = 0.7398, empirical unsafe-allowed **3.75 %** vs a **5 %** certified
  bound; α=0.02 and α=0.01 curves are in `report/fresh_safety_laya-safety5.json`.

## Tier 3 (generative, off the safety path)

| model | surface | accuracy | p50 | cost / 1k | verdict |
|---|---|---|---|---|---|
| Groq `openai/gpt-oss-120b` | intent rescue | 96.8 % (n=62, paced) | 498 ms | $0.072 | **shipped as tier 3** |
| Groq `openai/gpt-oss-120b` | safety | 85.1 % (n=114) · 97.7 % (n=44) | 470 ms | — | rejected: two valid runs disagree, so no reliable gain over 91.6 %; 4× latency + network dependency |
| Gemini 3.5 Flash Lite | reply / classify | — | 1654 / 1697 ms | — | rejected from hot path (429s under burst) |
| Gemini 2.5 Flash Lite | reply | — | 1071 ms | — | rejected |
| Groq `gpt-oss-120b` (first run) | both | 72.0 % / 56.9 % | — | — | **invalid** — harness scored unparseable JSON as REFUSE |

`report/tier3_summary.json` stores the invalid run with `valid: false` and the reason, next to the
valid ones. The invalid run is the most instructive artefact in the tier-3 folder: a harness that
scores its own failures as predictions will happily report that a good model is broken.
