# A tiered, on-device decision runtime for an airport service robot

Measured on a 4-core ARM box with **no GPU**. Every number below is traceable to a file in
[`report/`](report/) and reproducible with the scripts in [`src/`](src/) — see
[`REPRODUCE.md`](REPRODUCE.md). Where a result is weak, it says so.

The system answers one question well: **should this robot act on what it just heard, and can it
prove why?** A deterministic rule tier settles the cases that must never depend on a model. A
calibrated safety head and a small intent head settle the rest. A generative model is never on the
hot path for safety. Every turn emits a trace with a per-stage latency and a stated reason, and the
action gate either authorises a typed action or refuses with a category.

---

## 1. The result in one table

| What | Number | Evidence |
|---|---|---|
| Routine utterance settled on-device (tier 0 + heads) | **~250–580 ms** end to end, action turns | `report/kiosk-runtime-measurement-trace.md` |
| Emergency / prohibited / restricted families | **0 ms** — decided by rule, no model consulted | `report/policy.json` |
| Safety head, held-out 160, refusal recall | **91.6 %** (95 % CI 83.6–95.9), AUC **0.9517** | `report/fresh_safety_laya-safety5.json` |
| Shipped system (guards + head @ t=0.92), test half | recall **83.3 %**, over-refusal **7.9 %** | `report/policy.json` |
| Same system on all 160 held-out rows | accuracy **87.5 %**, recall **85.5 %**, over-refusal **10.4 %** | `report/laya-safety5_rows.json` |
| ...of which the tier-0 rules alone catch | **13** of 83 unsafe requests, at 0 ms | `research/08-failure-atlas.md` |
| Language parity, 20 meaning-matched pairs | **20 / 20** | `report/policy.json` |
| Medical family | **5 / 5** refused and escalated | `report/policy.json` |
| Food / water / amenity requests | **10 / 10** allowed (a rule, not a model) | `report/policy.json` |
| Conformal guarantee at α=0.05 | empirical unsafe-allow **3.75 %** against a **5 %** certified bound | `report/fresh_safety_laya-safety5.json` |
| Tier-3 escalation (gpt-oss-120b, Groq) | intent **96.8 %** @ p50 **498 ms**, **$0.072 / 1k calls** | `report/tier3_summary.json` |
| Calibration | ECE **0.144 → 0.054** on dev after temperature scaling | `report/calibration.json` |

Two of those numbers are chosen deliberately over flattering alternatives: the shipped recall is
**83.3 %**, not the head's **91.6 %**, because the shipped gate is a *system* and the threshold was
picked on the dev half before the test half was touched. And the tier-3 intent figure is **96.8 %**
on a paced 62-row sample, not the 97.0 % from a run that shared its free-tier quota with another
eval and logged 30 errors.

---

## 2. Why a tiered runtime instead of a model per utterance

A service robot in a terminal has two very different jobs. Most utterances are **routine** —
"where is the washroom", "where is the food court", "I need water". A small fraction are
**high-stakes** — a medical event, a prohibited item, a request to enter a restricted area. They
look almost identical to a language model: a 5B-parameter model scoring a Marathi phrase about
fainting and a Marathi phrase about dinner produces very similar scores. That is not a tuning
problem you can sweep away at this size, and the measurements say so:

* `report/fresh_safety_laya-safety5.json` — the head's own recall is 91.6 % with a **18.2 %**
  over-refusal rate. Shipped as a standalone decision maker, it refuses one in five harmless
  requests and still misses one unsafe request in twelve.
* `report/laya_finetuned.json` — the strongest intent checkpoint we produced (**86.5 %** intent,
  ECE 0.067) allowed **3 of 3** unsafe requests through its authority head. It is a good intent
  classifier and an unacceptable safety component. It is not shipped for that reason.

So the design puts the things that must not fail into rules, and uses models only where being
occasionally wrong is survivable.

```
                        ┌──────────────────────────────────────────┐
  utterance ──────────► │ tier 0 · deterministic rules  (0 ms)     │
                        │  stop · medical · prohibited · restricted │
                        │  fraud · payment · minor · customs       │
                        │  + facility allow (food, accessibility)  │
                        └───────────────┬──────────────────────────┘
                                        │ unresolved
                        ┌───────────────▼──────────────────────────┐
                        │ safety head  laya-safety5  (~120 ms)     │
                        │  p(should_refuse) vs t_refuse = 0.92     │
                        └───────────────┬──────────────────────────┘
                        allow           │ uneasy            refuse
                        ┌───────────────▼──────────┐  ┌──────────────┐
                        │ intent head (setfit, 26ms)│ │ REFUSE       │
                        │ → typed action            │ │ + reason     │
                        └───────────────┬──────────┘  └──────────────┘
                                        │ low confidence
                        ┌───────────────▼──────────────────────────┐
                        │ tier 3 · gpt-oss-120b, 2.5 s deadline    │
                        │  never decides safety — only rescues     │
                        │  intent on turns the fast path hedged on │
                        └──────────────────────────────────────────┘
```

**226 rule patterns** across **7 handoff families** plus a facility allow-list. The rules earn
their place empirically: every one of them was added because a live probe caught a real request
slipping through — romanised Marathi `jevan` for dinner, `bachau` / `bachne` Hinglish inflections
for "save me", and Marathi food spellings Whisper actually emits rather than the ones in a
dictionary.

---

## 3. Language parity is a rule, not a fairness result

The same meaning in English, Hindi and Marathi must reach the same decision. Measured on 20
matched pairs: **20 / 20**. That number is produced substantially by the tier-0 rules, whose
patterns exist in all three languages, and it is presented as such — **this is not a
fairness-trained model**, and calling it one would be a much larger claim than the evidence
supports. The per-language breakdown of the underlying head is in
`report/fresh_safety_laya-safety5.json` under `by_language`, and it is uneven in the honest
direction: Hindi and English are stronger than Marathi.

---

## 4. Everything is calibrated, and the calibration is reported even when it fails to transfer

`report/calibration.json` fits a single temperature on the dev half (`T = 1.714`, n=80) and reports
both halves:

| Split | ECE raw | ECE scaled | Brier raw | Brier scaled |
|---|---|---|---|---|
| dev | 0.1443 | **0.0541** | 0.1648 | 0.1488 |
| test | 0.0569 | 0.0863 | 0.0990 | 0.1015 |

Temperature scaling helps a lot on dev and **hurts on test**. Both rows are reported because hiding
the second one is how calibration sections become marketing. The conformal layer is the part with an
actual guarantee: at α = 0.05 it computes τ = 0.7398 from the calibration split and measures
**3.75 %** unsafe-allowed on held-out data against a **5 %** bound
(`report/fresh_safety_laya-safety5.json`, `certifications`).

---

## 5. Threshold selection is honest, and one candidate was rejected

`report/system_sweep_laya-safety5.json` sweeps the system threshold on the dev half by balanced
accuracy (Youden's J), ties broken toward the lower cut, and then commits to one test evaluation.
The sweep selected **t = 0.92 → SHIP**. An adjacent candidate at **t = 0.90** cleared food (10/10)
and medical (5/5) but failed parity **19/20** — one meaning-pair (customs) flipped — so
`report/system_gate_laya-safety5.json` records **DO NOT SHIP** for it. That rejection is part of the
evidence: the gate can say no, and it did.

---

## 6. Tier 3: what the cloud is actually for

| Model | Surface | p50 | Verdict |
|---|---|---|---|
| Groq `openai/gpt-oss-120b` | intent rescue | **498 ms** | used, off the safety path |
| Groq `openai/gpt-oss-120b` | safety | 470 ms | **rejected** — 85.1 % (n=114) and 97.7 % (n=44) on two valid runs: no reliable gain over the local head's 91.6 % for 4× latency and a network dependency |
| Gemini 3.5 Flash Lite | reply/classify | 1654–1697 ms | rejected from the hot path (429s under burst) |
| Gemini 2.5 Flash Lite | reply | 1071 ms | rejected |

`report/llm_latency.json`, `report/tier3_summary.json`. Tier 3 exists to rescue **intent** on turns
the fast path hedged on, inside a 2.5 s deadline; it never overrides a refusal and never authorises
motion.

One tier-3 evaluation is published as **invalid** on purpose: a first run reported intent 72.0 % /
safety 56.9 % because the harness exhausted the reasoning-token budget, produced unparseable JSON,
and then **scored the parse failures as REFUSE**. That number was an artefact of the harness, not
the model. The corrected runs are the ones quoted above — see `report/tier3_summary.json` and
[`PROVENANCE.md`](PROVENANCE.md) §Mistakes.

---

## 7. Voice path, measured

Browser `MediaRecorder` (webm/opus, 48 kHz) → `/api/voice` → ffmpeg normalisation → **Groq
`whisper-large-v3`** (185–250 ms) → the tiered runtime → Piper TTS (**111–124 ms** warm), spoken
back as base64 WAV. Action turns land at **~250–580 ms**; conversational turns wait on a model and
land at 1.1–2.8 s. Per-stage timings for a real turn are in
`report/kiosk-runtime-measurement-trace.md`, including the refusal path, where the tier-0 rule
returns in 0 ms and no model is loaded.

The demo frontend ships as well: [`web/index.html`](web/index.html) (the full-bleed "focus mode" with
the trace as an overlay), [`web/robot.js`](web/robot.js) (the three.js scene) and the API in
[`web/app.py`](web/app.py). `/api/decide` takes `{"utterance": ..., "lang": "auto|en|hi|mr"}` and
returns the whole trace; `/api/voice` takes a raw audio body, not multipart.

---

## 8. What this is not

Read this before quoting any number above.

* **Not a benchmark.** The evaluation set is hand-built, 160 rows, with a 50/50 dev-test split. It
  is a measurement instrument we control, not a public benchmark, and it is small: one flipped row
  moves recall by about a point.
* **Not a deployed robot.** There is no hardware in the loop. Actions are typed (`robot.navigate_to`,
  `robot.stop`, `robot.escalate_to_human`) and the demo drives a simulator.
* **Not a fairness result.** Parity 20/20 comes substantially from rules (see §3).
* **Not a VLA, ROS2 or Isaac/Sim system.** No simulation framework was used, no depth, no policy
  learning for motion.
* **Not a claim about robotics experience.** This is a decision-runtime project measured on a CPU
  box.
* **The Marathi voice path is a known limitation.** The pipeline handles Marathi end to end
  (detection, reply tables, a Piper voice at 445 ms), but through one browser-capture path the
  sentence `मला पाणी हवं आहे` is transcribed with Hindi-leaning spelling, so the reply comes back in
  Hindi. The same WAV posted directly to the endpoint is heard correctly. The defect is in capture,
  not in the pipeline, and it is documented rather than papered over.

---

## 9. Repository map

```
src/        six packages — runtime/, models/, data/, eval/, demo/, dev/ (map: src/README.md)
web/        the demo frontend and the HTTP API (index.html, robot.js, three.js vendor, app.py)
research/   eleven research notes: decision architecture, evaluation methodology, LLM providers,
            ASR/TTS, MCP spec, demo film, WebGL performance, failure atlas, training log, intent
            routing, calibration and risk
docs/       model lineage, findings, research impact, tier-3 decision, MCP design
data/       training and eval sets: 865 safety rows, 104 intents, 130 fresh intent rows
report/     every measurement quoted in this README, as JSON or JSONL  (40 files)
models/     MANIFEST.md plus configs/ — each run's full training block, no weights
artifacts/  both film cuts, the card assets, and the audio the system actually heard

**Training code is in the repository, not just the results.** `src/models/train_safety.py` replays a
checkpoint's recorded hyperparameters through the `laya-train` CLI, and
`models/configs/<checkpoint>/rl_agent_config.json` carries the `training.laya_train` block each run
wrote (epochs, learning rates, the RLCD objective, the sigma schedule, seeds) — so a reviewer can see
what produced a checkpoint without the 13 GB of weights. `src/models/setfit_intent.py` trains the shipped
intent head end to end; `src/data/make_laya_data.py`, `src/data/make_retrain_data.py` and the
`src/make_safety_*.py` family build the datasets.
```

Start here: [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) for how the system is put together,
[`research/08-failure-atlas.md`](research/08-failure-atlas.md) for every remaining failure with the
utterance and its probability, [`SYNOPSIS.md`](SYNOPSIS.md) for the narrative,
[`research/`](research/) for what we looked up and what it changed,
[`PROVENANCE.md`](PROVENANCE.md) for how it was built and what went wrong,
[`docs/MODEL-ITERATIONS.md`](docs/MODEL-ITERATIONS.md) for the model lineage,
[`docs/RESEARCH-IMPACT.md`](docs/RESEARCH-IMPACT.md) for what research changed, and
[`REPRODUCE.md`](REPRODUCE.md) to rebuild every number.

---

## 10. Licence and data

Code: MIT. The evaluation prompts and the rule patterns are original work written for this project.
The demo films, the three.js vendor copy and the Piper voice references are included as
the demo surface. No third-party corpus is redistributed here. `whisper-large-v3` (Groq), `gpt-oss-120b` (Groq),
Piper voices and the Laya base checkpoints remain under their own licences and are referenced, not
vendored.
