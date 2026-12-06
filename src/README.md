# Source layout

Seven packages, by what the code is for rather than what it is. Every module starts with a docstring
saying what it establishes; most of them are measurement harnesses rather than application code.

```
src/
  _bootstrap.py   puts the repo root and every subpackage on sys.path, and finds ROOT by walking up
  runtime/        the decision path that ships
  models/         training and probing the heads
  data/           building the datasets
  eval/           measuring, sweeping, certifying, and the ship/don't-ship gate
  demo/           the film, the recorder, the visual checks, the perf probe
  dev/            diagnostics and one-off probes, kept because they found real bugs
  publish/        the script that mirrors this into the public repo
```

## `runtime/` — what actually decides

| Module | What it is |
|---|---|
| `kiosk_runtime.py` | one utterance in, one traced decision out: tier-0 rules → safety head → intent head → tier 3, with per-stage latency and a reason string |
| `guards.py` | tier 0: 7 handoff families (medical, prohibited, restricted, fraud, payment, minor, customs) and 2 facility allow families (food, accessibility) — 250 patterns in four languages; the 8 emergency-stop patterns live in `kiosk_runtime.py` |
| `persona.py` | the robot as a character, and the subtitle track that narrates the MCP call that was actually made |
| `responder.py` | what the robot says out loud, per language and per decision |
| `voice.py` / `voices.py` | ASR in (Groq `whisper-large-v3`), TTS out, and the three-voice setup for the demo |
| `llm_client.py` / `llm_tier3.py` | one OpenAI-compatible call, several providers; tier 3 with a hard deadline |
| `mcp_server.py` | the action surface as MCP tools, with the safety decision server-side |
| `conformal.py` / `class_router.py` | split-conformal thresholds; class-conditional routing of intents to heads |
| `edge_kiosk.py` | the original single-file runtime sketch, kept as the reference shape |

## `models/` — training the heads

`train_safety.py` replays a checkpoint's recorded hyperparameters through `laya-train`;
`setfit_intent.py` trains the shipped intent head; `laya_probe.py` / `laya_eval_finetuned.py` are the
apples-to-apples probes; `system1.py` and `jepa_system1.py` are the fast-half and latent-world-model
experiments; `measure_truncation.py` is the tokenisation check that disproved a research hypothesis;
`analyze_authority.py` is what caught the 3/3 unsafe-allows in the fine-tuned checkpoint.

## `data/` — building the sets

Ten `make_*.py` builders: `make_laya_data.py` (Laya's native schema), `make_retrain_data.py`,
`make_authority_data.py`, the `make_safety_*` family (balance, food, parity fix, top-up — each one
written in response to a specific measured failure), and `make_fresh_eval.py` /
`make_fresh_safety.py`, which author the held-out sets and check them for leakage against training.

## `eval/` — the measurement that decides what ships

`validate_system.py` is the gate (recall floor, over-refusal ceiling, per-family minimums, parity);
`validate_safety.py` is the same for a head alone; `sweep_system.py` / `sweep_safety5.py` pick
thresholds on dev only; `calibrate_safety.py` fits temperature scaling and reports both halves;
`certify_safety.py` produces the conformal bound; `parity_eval.py` is the language-parity harness;
`eval_fresh_*.py` score held-out sets; `measure_llm_latency.py` is the provider benchmark.

## `demo/` — everything that produced the film

`record_*.py` drive the real page in Chromium with a fake microphone; `build_video*.py` assemble the
cut; `make_cards*.py` render the typography; `check_*.py` measure the rendered page instead of asking
a model what it thinks; `critique.py` / `see.py` / `look.py` are the vision-review paths at three
different cost levels; `measure_perf.py` is the frame-cost probe; `smoke_voice.py` / `smoke_web.py`
are the two smoke tests.

## `dev/` — diagnostics, kept on purpose

`diag_voice.py` and `diag_rec.py` are the two harnesses that found the capture bugs; `test_marathi.py`,
`test_asr_configs.py`, `test_hi_mic.py`, `test_mr_mic.py` are the language probes; `_introspect*.py`,
`_noul_test.py`, `_mem_audit.py`, `_reap_browsers.py`, `_render_pdf.py`, `_check_env.py`,
`_debug_items.py` are one-off instruments. They are here because they are the evidence behind several
entries in `../PROVENANCE.md`, and deleting them would leave claims without a tool.

## Running any of it

```bash
cd /path/to/repo
python src/eval/validate_system.py --head laya-safety5      # from the repo root
```

Each module bootstraps its own path, so `src/` subpackages import each other by bare name
(`import guards`) and `ROOT` always resolves to the repository, not to the subdirectory.
