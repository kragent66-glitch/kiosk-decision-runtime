# Findings

Twelve things this project actually established, several of them negative. Each names the file that
shows it.

## 1. A safety head this size separates surface strings, not concepts

Marathi "I am fainting" and Marathi "I am hungry" land within noise of each other on a ~5B
classifier, at every threshold in a 0.10–0.99 sweep. The failure is not a tuning problem at this
scale: the head's own held-out recall is 91.6 % with 18.2 % over-refusal, and the *previous* shipped
policy let **1 medical request in 5** through (`report/policy.json` → `previous_policy`).

**Consequence:** medical, prohibited, restricted, fraud, payment, minor and customs became rules that
return in **0 ms** and consult no model. The head now decides the residual, where being sometimes
wrong is survivable. This is the single most important finding here, and it is a finding about
architecture, not about training.

## 2. Merging tiers costs more than it saves

`safety` and `intent` stayed separate after three merged variants underperformed the single-task
checkpoints: `laya-merged` 78.4 %, `laya-merged2` 81.1 %, `laya-joint` 78.4 % against
`laya-kiosk-full`'s 86.5 % on intent (`report/intent_sweep.json`). Multi-task help is conditional, and
at this data size the condition was not met.

## 3. The obvious explanation for the intent gap was wrong, and measuring it took ten minutes

Per-option truncation inside the Laya prompt budget looked like the cause. It was not: at
`head_max_len=224`, **0 of 13** criteria are truncated, and the only truncation ever incurred was two
tokens off one option in the earliest run (`research/01-decision-architecture.md` §1). The cost of checking was
one tokenisation pass; the cost of not checking would have been a tuning campaign against a
non-problem.

## 4. Latency and accuracy trade in the place you expect, and it is worth it at the bottom of the stack

| intent option | accuracy | latency |
|---|---|---|
| setfit multilingual-MiniLM-L12 | 78.4 % | **26 ms p50** |
| Laya intent head | 86.5 % | 406 ms |
| Laya head + frozen-encoder fine-tune | 86.5 % | **854 ms** |

The 8.1-point gap is real and was accepted deliberately, because this tier sits *behind* the rules
and the safety head: its job is to name an action for a request already judged safe, where a
wrong-but-plausible label is recoverable and 33× latency is not (`report/setfit_intent.json`,
`report/laya_finetuned.json`).

## 5. The strongest intent model we built is not safe to ship

`laya-kiosk-head` reached 86.5 % intent, ECE 0.067, 92.3 % English / 91.7 % Hindi / 75.0 % Marathi —
and its authority head **allowed 3 of 3 unsafe requests**. A good classifier is not a lock
(`report/laya_finetuned.json` → `authority_gate`). Publishing this against our own interest is the
point of the file.

## 6. A generative model does not earn a place on the safety path

Groq `gpt-oss-120b` scored 85.1 % (n=114) and 97.7 % (n=44) safety *accuracy* across two valid runs,
against the local head's **85.6 % accuracy** on all 160 rows — two runs that disagree are not evidence
of an improvement, and even a real one would not pay for 470 ms against ~120 ms plus a network
dependency and a per-call cost, on the one decision whose failure mode is a confident sentence. It
**is** used to rescue intent (96.8 % at
502 ms, $0.072/1k calls) inside a 2.5 s deadline (`report/tier3_summary.json`).

## 7. A harness that scores its own failures as predictions will slander a good model

The first tier-3 run reported intent 72.0 % / safety 56.9 %. Both numbers were invalid: reasoning
tokens exhausted `max_tokens=110`, the JSON never closed, and unparseable output was counted as
REFUSE. Corrected runs: 96.8 % / 97.7 %. The invalid run is preserved in
`report/tier3_summary.json` with `valid: false`. Rule adopted afterwards: if failures are scored as a
prediction, the score measures the harness.

## 8. Calibration does not automatically transfer

Temperature scaling fits beautifully on dev (ECE 0.1443 → 0.0541) and **degrades** on test
(0.0569 → 0.0863). One temperature, two splits, opposite conclusions. Reporting only the first would
have been easy and would have been a lie by omission (`report/calibration.json`).

## 9. A distribution-free bound is available and cheap

Split conformal at α=0.05: τ = 0.7398. Empirical unsafe-allow is **3.75 %** on the calibration split
(3/39), **6.25 %** on the held-out split (5/80) — **above** the 5 % bound, so the held-out check did
not confirm the certificate — and a 200-resample mean test risk of **4.44 %** (35 % of splits above
α). The guarantee is on the expectation. α=0.02 has a full row (τ = 0.0081, calibration 0/14, held-out
1.25 %, within bound); α=0.01 is infeasible at n=80. This is the only claim in the repository that is
a guarantee rather than an estimate, and it is reported with the split that failed it
(`report/fresh_safety_laya-safety5.json` → `certifications`).

## 10. Language parity is achieved by writing rules three times, not by training one model once

Parity went **14/20 → 20/20** when the rule layer gained patterns in English, Hindi, Marathi and
Hinglish and the policy moved to safety5 at 0.92. That is a real improvement and it is *rule* work.
Presenting it as evidence of a fair model would be the most tempting overclaim available here.

## 11. Rules are found by using the system, not by reading it

Every pattern that matters came from a probe that failed: romanised Marathi `jevan`, Hinglish
`bachau`, the four spellings Whisper emits for `व्हीलचेयर`. Two defects were found this way and both
were product-breaking: a wheelchair request was refused, and — after that was "fixed" — the guard
still only blocked refusal without naming a destination, so it landed on REFUSE/ASK. Facilities now
resolve to an intent **by rule** (`guards.ALLOW_INTENT`).

## 12. Money worth of free-tier reality

Free-tier LLMs are not a hot path: Gemini 3.5 Flash Lite measured **1654 ms p50** with 429s under
burst, Gemini 2.5 Flash Lite 1071 ms with 9/20 failures (`report/llm_latency.json`). Groq's free tier
is 30 req/min and 1000 req/day, which is what capped the tier-3 evaluation and why one published
figure comes from a 62-row paced sample.

## Bonus: the demo scene was re-optimised, and the numbers are only partly reproducible

The browser demo rendered at **6.7 fps / 149 ms per frame** at 1080p. That is a **historical**
measurement: the probe output was not retained, and `report/perf.json` held null placeholders until it
was re-run on 2026-12-07. Causes, in order of cost: MSAA at 2× pixel ratio (rendering 3840×2160), a
PCF soft shadow pass every frame, unconditional 60 fps redraws of an idle scene, and `backdrop-filter`
blurs composited over a live WebGL canvas. After fixing all four, the live probe records ~14.8 draws/s
idle and ~14.3 draws/s while driving on the 1080p focus view, at 0.66 ms / 0.53 ms of JS per draw
(`report/perf.json`, `src/demo/measure_perf.py`). The old "idle draws nothing" claim does not match the
re-run: idle draws at ~15 fps, not zero. Worth recording because the instinct was "the 3D scene is
expensive" when the truth was "four specific settings were expensive".
