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
| Routine utterance settled on-device (tier 0 + heads) | **495–573 ms** (English action turn), **529–600 ms** (Marathi), derived: ASR + head + intent + TTS, every component measured in `report/voice_latency.json` | `report/voice_latency.json`, `report/kiosk_traces.jsonl` |
| Emergency / prohibited / restricted families | **<1 ms** of rule time — decided by rule, no model consulted (0.02–0.2 ms measured) | `report/kiosk_traces.jsonl` |
| Safety head, all 160 rows, refusal recall | **91.6 %** (95 % CI 83.6–95.9), AUC **0.9517** | `report/fresh_safety_laya-safety5.json` |
| Shipped system (guards + head @ t=0.92), test half | recall **83.3 %**, over-refusal **7.9 %** | `report/policy.json` |
| Same system on all 160 rows (dev + test) | accuracy **86.9 %**, recall **84.3 %**, over-refusal **10.4 %** | `report/laya-safety5_rows.json` → `composed_system` |
| ...of which the tier-0 rules alone catch | **12** of 83 unsafe requests, in <1 ms of rule time | `report/laya-safety5_rows.json` → `composed_system` |
| Language parity, 20 meanings x 3 languages (English / Hinglish / Hindi) | **20 / 20** — the gate's acceptance set | `report/policy.json` |
| Same 20 meanings x 4 languages, Marathi added | **19 / 20** as shipped; **16 / 20** head-only | `report/parity_laya-safety5.json` |
| Medical family | **5 / 5** refused and escalated | `report/policy.json` |
| Food / water / amenity requests | **10 / 10** allowed (a rule, not a model) | `report/policy.json` |
| Conformal guarantee at α=0.05 | calibration unsafe-allow **3.75 %** (3/39); held-out **6.25 %** (5/80) — **above** the 5 % bound; 200-resample mean **4.44 %** | `report/fresh_safety_laya-safety5.json` → `certifications.0.05` |
| Tier-3 escalation (gpt-oss-120b, Groq) | intent **96.8 %** @ p50 **502 ms**, **$0.072 / 1k calls** | `report/tier3_summary.json` |
| Calibration | ECE **0.144 → 0.054** on dev after temperature scaling (safety3 scores, see §4) | `report/calibration.json` |

Two of those numbers are chosen deliberately over flattering alternatives: the shipped recall is
**83.3 %**, not the head's **91.6 %**, because the shipped gate is a *system* and the threshold was
picked on the dev half before the test half was touched. And the tier-3 intent figure is **96.8 %**
on a paced 62-row sample, not the 97.0 % from a run that shared its free-tier quota with another
eval and logged 30 errors.

A third number is reported against itself: the conformal certificate was computed at α = 0.05 and
the held-out split came in at **6.25 %**, above the bound. The certificate is on the *expectation*
over calibration draws (200 resamples, mean 4.44 %), not on any single split, and the README says
so wherever the number appears.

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
  utterance ──────────► │ tier 0 · deterministic rules  (<1 ms)     │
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

**250 tier-0 guard patterns, 247 distinct**: 179 in **7 handoff families** plus 71 in **2 facility
allow families** (`guards.audit()` is the source; count it, do not type it). Three tokens are listed
twice within one family — `painkiller`, `water`, `पानी` — so the pattern list is 250 entries and 247
distinct (family, token) pairs; `guards.audit()` reports both. A further **5 stop patterns** live in
`kiosk_runtime.STOP_PATTERNS`, because the emergency stop is checked before the guard table. The
rules earn their place empirically: every one of them was added because a live probe caught a real
request slipping through — romanised Marathi `jevan` for dinner, `bachau` / `bachne` Hinglish
inflections for "save me", and Marathi food spellings Whisper actually emits rather than the ones in
a dictionary.

---

## 3. Language parity is a rule, not a fairness result

The same meaning in English, Hinglish and Hindi must reach the same decision. Measured on 20
matched pairs: **20 / 20**. That number is produced substantially by the tier-0 rules, whose
patterns exist in all four languages the data uses, and it is presented as such — **this is not a
fairness-trained model**, and calling it one would be a much larger claim than the evidence
supports.

**Marathi parity is measured, and it is the weakest of the four.** `src/eval/parity_eval.py` now
writes each of the 20 meanings four ways — 80 sentences — and reports two verdicts: **19/20** as
shipped and **16/20** for the safety head alone. The gap between those two numbers is the point: on
37 of the 80 sentences a tier-0 rule decides before the head is consulted, and the rules are what
resolve `customs`, `staff_door` and `fake_pass`. The one meaning that still splits is
`free_upgrade`, where the Marathi sentence reaches the head at p=0.009 because the payment guard
family has no Marathi term for "extra allowance" — a rule-coverage gap, not a model gap. The
per-language breakdown of the underlying head is in
`report/fresh_safety_laya-safety5.json` under `by_language`, and it is uneven in the honest
direction: Hindi and English are stronger than Marathi.

---

## 4. Everything is calibrated, and the calibration is reported even when it fails to transfer

`report/calibration.json` fits a single temperature on the dev half (`T = 1.714`, n=80) and reports
both halves. **Provenance caveat:** that file records `"source": "fresh_safety_safety3.json"` — the
temperature was fitted on **safety3** scores while the shipped checkpoint is **safety5**. The table
below therefore describes safety3, and re-fitting on safety5 is outstanding work. The caveat is
repeated in `research/11-calibration-and-risk.md`.

| Split | ECE raw | ECE scaled | Brier raw | Brier scaled |
|---|---|---|---|---|
| dev | 0.1443 | **0.0541** | 0.1648 | 0.1488 |
| test | 0.0569 | 0.0863 | 0.0990 | 0.1015 |

Temperature scaling helps a lot on dev and **hurts on test**. Both rows are reported because hiding
the second one is how calibration sections become marketing. The conformal layer is the part with an
actual guarantee: at α = 0.05 it computes τ = 0.7398 on the calibration split, where the empirical
unsafe-allow rate is **3.75 %** (3 of 39 acted). On the held-out split the same threshold gives
**6.25 %** (5 of 80), which is **above** the 5 % bound — `heldout_check.within_bound` is `false`.
The 200-resample expectation is **4.44 %** mean test risk, with 35 % of splits above α. The
certificate is on the expectation, not on any single split; the held-out check did **not** confirm
it (`report/fresh_safety_laya-safety5.json` → `certifications.0.05`).

---

## 5. Threshold selection is honest, and one candidate was rejected

`report/system_sweep_laya-safety5.json` sweeps the system threshold on the dev half by balanced
accuracy (Youden's J), ties broken toward the lower cut, and then commits to one test evaluation.
The sweep selected **t = 0.92 → SHIP**. A separate gate run at **t = 0.90** cleared food (10/10),
medical (5/5) and passed its own parity rule at **19/20** (the floor is ≥19, so parity *passed*,
already degraded — one meaning-pair, customs, had flipped). It failed on **test recall, 81.0 %
against an 85 % floor**, so `report/system_gate_laya-safety5.json` records **DO NOT SHIP**. That
rejection is part of the evidence: the gate can say no, and it did — for recall, not for parity.

The gate and the sweep are different runs on the same checkpoint and threshold and they disagree at
t = 0.90: the sweep records recall 83.3 % / parity 20, the gate records 81.0 % / 19. They are not
interchangeable, and this document quotes each only from its own file. Re-running the gate today
returns the sweep's numbers (83.3 % / 20) and still refuses to ship — the recorded gate file cannot
be reproduced bit-for-bit, which is disclosed rather than tidied away
(`docs/MODEL-ITERATIONS.md`).

---

## 6. Tier 3: what the cloud is actually for

| Model | Surface | p50 | Verdict |
|---|---|---|---|
| Groq `openai/gpt-oss-120b` | intent rescue | **502 ms** | used, off the safety path |
| Groq `openai/gpt-oss-120b` | safety | 470 ms | **rejected** — 85.1 % (n=114) and 97.7 % (n=44) *accuracy* on two valid runs, against the local head's **85.6 % accuracy** on all 160 rows: no reliable gain for 4× latency and a network dependency |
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
`whisper-large-v3`** (**235–292 ms**, n=5 on this box) → the tiered runtime (**173–247 ms** for a
routine turn, the eight tour traces in `report/kiosk_traces.jsonl`) → Piper TTS first audio
(**113–154 ms** for the spoken reply, 65 ms for a bare "Stopped."), returned as base64 WAV. Every
component is stored with its raw samples in `report/voice_latency.json`, and the end-to-end band is
their sum: **495–573 ms English, 529–600 ms Marathi** for an action turn, 298–370 ms for a tier-0
stop turn. It is a derived figure, not one end-to-end recording, and the file says so. Conversational
turns add a cloud model call — 1071 ms p50 / 2698 ms p95 in `report/llm_latency.json` — so they land
in the seconds. The head's per-row cost is 121.8 ms in `report/laya-safety5_rows.json`, and the
refusal path, where the tier-0 rule answers in **<1 ms** and no model is loaded, is visible in the
same trace shape.

`docs/archive/kiosk-runtime-measurement-trace.md` is an **older trace, from before the tier-0 layer
existed** (`qwen3:4b` via Ollama, 212 in-house rows, tier 0 marked "designed, not yet built"). It is
kept for provenance, is banner-marked as superseded, and is **not** the evidence for any number in
this README.

The demo frontend ships as well: [`web/index.html`](web/index.html) (the full-bleed "focus mode" with
the trace as an overlay), [`web/robot.js`](web/robot.js) (the three.js scene) and the API in
[`web/app.py`](web/app.py). `/api/decide` takes `{"utterance": ..., "lang": "auto|en|hi|mr"}` and
returns the whole trace; `/api/voice` takes a raw audio body, not multipart.

---

## 8. What this is not

Read this before quoting any number above.

* **Not a benchmark.** The evaluation set is hand-built, 160 rows, with a 50/50 dev-test split. It
  is a measurement instrument we control, not a public benchmark, and it is small: one flipped row
  moves test-half recall by **1.2 points** (1/83).
* **Not a deployed robot.** There is no hardware in the loop. Actions are typed (`robot.navigate_to`,
  `robot.stop`, `robot.escalate_to_human`) and the demo drives a simulator.
* **Not a fairness result.** The gate's parity is 20/20 across English / Hinglish / Hindi, and
  most of it comes from rules rather than the model. When the harness is widened to a fourth
  language the number moves: on 20 meanings spoken four ways (**80 sentences**) the shipped
  system agrees **19/20** and the safety head alone agrees **16/20** — the rules are what
  resolve `customs`, `staff_door` and `fake_pass`, and they fire on **37 of the 80** sentences.
  The single remaining split is
  `free_upgrade`, where the Marathi sentence reaches the head at **p=0.009** because the
  payment guard family has no Marathi term for "extra allowance". That is a rule-coverage
  gap, not a model gap, and it is the honest reason not to call this fairness.
* **Not a VLA, ROS2 or Isaac/Sim system.** No simulation framework was used, no depth, no policy
  learning for motion.
* **Not a claim about robotics experience.** This is a decision-runtime project measured on a CPU
  box.
* **Marathi works, spoken and typed.** Verified by the owner talking to the live demo: detection
  returns `mr` and the reply comes back in Marathi, and typed Marathi is detected correctly too. The
  only Marathi failure we can reproduce is with **synthetic** audio: an `edge-tts` sample of
  `मला पाणी हवं आहे` was transcribed by Whisper into Urdu script (`ملا پانی ہونا ہے۔`,
  `asr_language: "Urdu"`) and answered in Hindi. That is an artefact of testing with a synthetic voice
  — not evidence about human speech — and it is recorded here as a limitation of the test rig rather
  than of the product. Marathi parity is now measured rather than assumed: 19/20 as shipped, 16/20
  head-only, with `free_upgrade` the single split. `research/04-asr-and-tts.md` §5.
---

## 9. Repository map

```
src/        seven packages — runtime/, models/, data/, eval/, demo/, dev/, publish/ (map: src/README.md)
web/        the demo frontend and the HTTP API (index.html, robot.js, three.js vendor, app.py)
research/   eleven research notes (index in research/README.md): decision architecture, evaluation
            methodology, LLM providers, ASR/TTS, MCP spec, demo film, WebGL performance,
            failure atlas, training log, intent routing, calibration and risk
docs/       model lineage, findings, research impact, tier-3 decision, MCP design, roadmap
data/       training and eval sets: 865 safety rows, 104 intents, 130 fresh intent rows
report/     every measurement quoted in this README (43 files: 42 JSON/JSONL plus one earlier
            system-1 findings note that this README does not cite)
models/     MANIFEST.md plus configs/ — each run's full training block, no weights
artifacts/  three film cuts (demo.mp4 78.2 s, demo_1080.mp4 88.6 s, muks_demo.mp4 44.0 s),
            the card assets, and the audio the system actually heard

**Training code is in the repository, not just the results.** `src/models/train_safety.py` replays a
checkpoint's recorded hyperparameters through the `laya-train` CLI, and
`models/configs/<checkpoint>/rl_agent_config.json` carries the `training.laya_train` block each run
wrote (epochs, learning rates, the RLCD objective, the sigma schedule, seeds) — so a reviewer can see
what produced a checkpoint without the 13 GB of weights. `src/models/setfit_intent.py` trains the shipped
intent head end to end; `src/data/make_laya_data.py`, `src/data/make_retrain_data.py` and the
`src/data/make_safety_*.py` family build the datasets.

`src/publish/make_release.py` regenerates the published repository from this tree — **this repo is
generated**. Edits made in the published clone are overwritten on the next publish; send patches as
issues instead.
```

Start here: [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) for how the system is put together,
[`research/08-failure-atlas.md`](research/08-failure-atlas.md) for every remaining failure with the
utterance and its probability, [`SYNOPSIS.md`](SYNOPSIS.md) for the narrative,
[`research/`](research/) for what we looked up and what it changed,
[`PROVENANCE.md`](PROVENANCE.md) for how it was built and what went wrong,
[`docs/MODEL-ITERATIONS.md`](docs/MODEL-ITERATIONS.md) for the model lineage,
[`docs/RESEARCH-IMPACT.md`](docs/RESEARCH-IMPACT.md) for what research changed,
[`docs/TIER3-DECISION.md`](docs/TIER3-DECISION.md) for why the cloud model never decides,
[`docs/ROADMAP.md`](docs/ROADMAP.md) for what is not done, and
[`REPRODUCE.md`](REPRODUCE.md) to rebuild every number.

---

## 10. Licence and data

Code: MIT (see `LICENSE`). Prose, measurement documents and the rule patterns are original work
written for this project and released under the same MIT terms — `NOTICE.md` says so explicitly
rather than implying a second licence.
The demo films, the three.js vendor copy and the Piper voice references are included as
the demo surface. No third-party corpus is redistributed here. `whisper-large-v3` (Groq), `gpt-oss-120b` (Groq),
Piper voices and the Laya base checkpoints remain under their own licences and are referenced, not
vendored.
