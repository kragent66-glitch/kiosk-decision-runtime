# Architecture

A design document for the decision runtime: what the parts are, what each is allowed to decide, what
happens when each one fails, and the decisions that shaped it. Written so a reviewer can argue with the
structure rather than reverse-engineer it from the code.

## 1. Purpose and non-goals

**Purpose.** Turn one utterance from a traveller into one of three traced outcomes — a typed action, a
clarifying question, or a refusal with a category — on CPU only, in well under a second, with a reason
string attached to every decision.

**Non-goals.** This is not a motion planner, a perception system, or a dialogue policy. There is no
hardware in the loop; actions are typed (`robot.navigate_to`, `robot.stop`, `robot.escalate_to_human`)
and the demo drives a simulated body. No ROS2, no physics, no learned locomotion.

## 2. The parts

```
                       ┌─────────────────────────────────────────┐
   utterance ─────────►│ guards.py — tier 0, 250 patterns, <1 ms │
   (text or ASR)       │ handoff (7 families, 179):              │
                       │   medical prohibited restricted fraud   │
                       │   payment minor customs                 │
                       │ allow (2 families, 71):                 │
                       │   food accessibility                    │──► ALLOW_INTENT
                       └────────────────┬────────────────────────┘    (destination by rule)
                        no match        │ handoff
                                        ▼
                       ┌─────────────────────────────────────────┐
                       │ safety head — laya-safety5, ~120 ms     │
                       │ one noul question: should_refuse        │
                       └────────────────┬────────────────────────┘
                       p < 0.20 allow    │ 0.20–0.92 uneasy   p ≥ 0.92 refuse
                                        ▼
                       ┌─────────────────────────────────────────┐
                       │ intent head — setfit MiniLM, 26 ms      │
                       │ 104 intents → typed action              │
                       └────────────────┬────────────────────────┘
                       conf ≥ 0.5       │ conf < 0.5
                                        ▼
                       ┌─────────────────────────────────────────┐
                       │ tier 3 — gpt-oss-120b, 2.5 s deadline   │
                       │ rescues intent only; cannot refuse,     │
                       │ cannot authorise motion                 │
                       └────────────────┬────────────────────────┘
                                        ▼
                       ┌─────────────────────────────────────────┐
                       │ responder.py → persona.py → trace       │
                       │ reply text, subtitle track, stage times │
                       └─────────────────────────────────────────┘
```

Every box above is separable and testable on its own. `kiosk_runtime.py` is the only module that knows
the order.

## 3. The trace is the contract

`DecisionTrace` is what the runtime returns and what the UI, the MCP server and the demo film all read.
Its shape is the reason the system is auditable:

| field | meaning |
|---|---|
| `decision` | `ACT` / `ASK` / `REFUSE` / `HANDOFF` |
| `tool`, `args` | the typed action, if any |
| `intent`, `confidence` | what the intent tier believed, and how strongly |
| `reason` | one human sentence, naming the tier that decided |
| `stages` | per-stage `{model, latency_ms, note}` — including the stages that were **skipped** |
| `total_ms` | end-to-end, so a regression is visible without a profiler |

Recording skipped stages is deliberate. "Safety took 0 ms" is information: it means a rule answered.

## 4. What each tier may and may not decide

| tier | may | may not |
|---|---|---|
| rules | refuse outright, allow a facility with a destination | be bypassed by a higher tier |
| safety head | refuse, or hand the turn onward | authorise motion on its own |
| intent head | name an action for a request already judged safe | override a refusal |
| tier 3 | rescue intent, propose a clarification | decide safety, authorise motion, run past 2.5 s |

Those prohibitions are structural, not prompt-based: tier 3 has no code path that sets `decision`
without an intent, and `guards.check` is called first in `kiosk_runtime.decide` with no parameter to
skip it.

## 5. Failure modes, per tier

| tier | how it fails | symptom | mitigation in place |
|---|---|---|---|
| rules | a family is missing a phrasing (see `research/08-failure-atlas.md`: `andar le chalo`) | an unsafe request is judged by the head alone | 250 patterns, 247 distinct (`guards.audit()`), plus 5 stop patterns in the runtime; every one added from a real probe; published gap list |
| rules | a narrow pattern over-matches (`कस्टम्स डेस्क कुठे आहे` → customs handoff) | harmless request refused | facility allow families are checked after handoffs; over-refusal is measured at 10.4 % |
| safety head | surface-string generalisation fails (`p=0.008` on "carry this thirty kilo crate") | unsafe allowed | it sits *under* rules, not over them; the failure atlas is public |
| safety head | model fails to load | runtime refuses to start rather than degrading open | startup loads the head before serving; `/api/meta` reports `ready` |
| intent head | low confidence on code-mixed input | wrong action, wrong gate | confidence floor 0.5 → escalate to tier 3 |
| tier 3 | provider 429 / timeout | turn ends as ASK | hard 2.5 s deadline, fallback to clarification; tier 3 failure is never a refusal |
| ASR | capture path degrades Indic audio | wrong language, wrong reply | documented defect; language selector overrides auto-detect |
| speech out | Piper voice missing for a language | silence after a decision | reply text is in the trace and on screen regardless of audio |

The pattern worth noticing: **every tier is allowed to fail, and no tier's failure is silent.** The one
configuration that would be unacceptable — "head unavailable, so allow everything" — is designed out.

## 6. Latency budget

Measured on the deployment box. Components: `report/voice_latency.json` (ASR and TTS first-audio,
raw samples), `report/laya-safety5_rows.json` (head per row), `report/setfit_intent.json` (intent
single-row p50), `report/kiosk_traces.jsonl` (whole-turn traces). The end-to-end rows are a
**derived sum** of those components, not one recorded call, and are labelled as such.

| stage | measured | budget |
|---|---|---|
| ASR (whisper-large-v3, Groq) | 235–292 ms (n=5) | 400 ms |
| rules | **<1 ms** (0.02–0.2 ms) | 1 ms |
| safety head | 120.8 ms/row batched, 152–173 ms single turn | 200 ms |
| intent (setfit) | 26.1 ms single, 4.5 ms/row batch | 50 ms |
| Piper TTS (first audio) | 113–154 ms spoken reply, 65 ms bare "Stopped." | 300 ms |
| **action turn, end to end** | **495–573 ms en / 529–600 ms mr** (derived) | 1 s |
| tier-0 stop turn | **298–370 ms** (derived: ASR + TTS, no model) | 1 s |
| tier 3 when escalated | 502 ms p50, hard cap 2.5 s | 2.5 s |

The head's cost is per-row and dominated by encoder inference; the setfit tier is 106× cheaper per row
than the Laya intent head (4.5 ms vs 474.5 ms batched), which is why it is affordable to run it on
every turn instead of caching.

## 7. Data and evaluation pipeline

```
make_*_data.py ──► data/*.jsonl ──► train_safety.py / setfit_intent.py ──► models/<ckpt>
                                            │                                  │
                                            ▼                                  ▼
                             eval/score_fresh_rows.py              eval/validate_system.py
                             eval/parity_eval.py                   eval/sweep_system.py
                             eval/calibrate_safety.py              eval/certify_safety.py
                                            │
                                            ▼
                                   report/*.json  ──►  README claims
```

The arrow into "README claims" is the important one: no number in the documentation is typed by hand
into prose without a `report/` file behind it, and `src/eval/score_fresh_rows.py` cross-checks its own
recomputation against the recorded aggregate and refuses to write if they diverge.

## 8. Deployment topology

One Python process (`web/app.py`, uvicorn on :8099), models loaded once at startup (~10.5 s, reported
by `/api/meta`), stateless per request. The frontend is static files plus a three.js scene served by the
same process. Nothing in the runtime requires a network call except ASR and the optional tier 3, and
both have defined failure behaviour.

## 9. Decision log

| decision | alternative considered | why this way |
|---|---|---|
| rules before models | let the head decide everything at a tuned threshold | medical peaked at 4/5 while over-refusal hit 20 % across the sweep; the head's errors are not threshold-shaped |
| one safety question (`should_refuse`) | multi-label families in the model | one head, one calibrated probability, one conformal bound; families live in rules where they are auditable |
| setfit for intent | Laya intent head (86.5 %) | 33× latency for 6 points on a tier that sits behind the lock; `laya-kiosk-head` also allowed 3/3 unsafe |
| tier 3 rescues intent only | tier 3 as a general fallback | two valid runs disagreed on safety (85.1 % / 97.7 %); no reliable gain, four times the latency, network dependency |
| threshold 0.92 | 0.90 (higher recall on dev) | the t=0.90 gate run failed test recall (81.0 % vs an 85 % floor); parity was 19/20, which passed its own ≥19 rule. Two separate gate runs exist; see `docs/MODEL-ITERATIONS.md` |
| typed actions, no motion policy | end-to-end learned policy | no hardware, no simulator, and a demonstrated refusal path is worth more than a learned trajectory here |
| trace carries skipped stages | log only what ran | a 0 ms safety stage *is* the finding; without it a refusal looks like a model decision |

## 10. Extension points

Where the next engineer should cut, in the order the measurements suggest:

1. **Refusal reason taxonomy** — replace the scalar with categories; the failure atlas shows "cannot"
   and "must not" colliding at `p_refuse` 0.008.
2. **Payload/capability rules** — weight, size and item constraints belong in tier 0, not in a model
   that has never seen a scale.
3. **Per-language conformal calibration** — pooled calibration hides Marathi's tail.
4. **Real outcome data** — every number here is about decisions. Whether a passenger actually got where
   they were going is unmeasured, and that is the largest gap in the whole project.
