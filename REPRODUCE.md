# Reproduce

Every number quoted in the README comes from one of these commands. Commands are tagged:

* **[no weights]** — runs on a fresh clone with `requirements.txt` only.
* **[weights]** — needs the 13 GB of checkpoints in `models/`, which are **not** in this repository
  (`models/MANIFEST.md` lists them; the Laya CLI and `laya`/`vegaml` wheels come with the
  checkpoints). These are the only commands that regenerate `report/*.json` from scratch.

The published repository is **generated** from a private project by `src/publish/make_release.py`.
Edits made in a clone are overwritten by the next publish — send patches as issues.

## Environment

CPU-only, 4 cores, no GPU. Python 3.11.

```bash
python -m venv .venv && . .venv/bin/activate
pip install torch --index-url https://download.pytorch.org/whl/cpu
pip install -r requirements.txt          # pinned versions, incl. the local-wheel caveat
```

`requirements.txt` records what the measurements were taken with. `laya` and `vegaml` are commented
out there because they are not public; everything tagged **[no weights]** runs without them.

Groq key for ASR and tier 3: export `GROQ_API_KEY` (never committed).

## Rules and the shipped policy  [no weights]

```bash
python src/runtime/guards.py         # prints the audit: families, pattern counts, allow intents
cat report/policy.json               # the shipped operating point and its acceptance results
```

`guards.py` prints JSON. The constants to check against the docs: 250 total patterns (179 handoff in
7 families, 71 allow in 2 families) plus 8 `STOP_PATTERNS` in `src/runtime/kiosk_runtime.py`.

## Claim checking  [no weights]

```bash
python src/eval/check_claims.py      # exits non-zero if any load-bearing prose claim drifts from report/
python src/dev/check_links.py        # exits non-zero on a broken relative link or dead src/ path
python src/dev/test_check_claims.py  # proves the checker itself fails on the lies it used to accept
```

`check_claims.py` recomputes **52 values** from `report/` and asserts **44 of them in prose**; the
rest are declared `INTERNAL` with a reason, and the checker fails if a value is neither quoted nor
declared, so a new number cannot be added and silently left unchecked. It also sweeps every `NN %`
and `NN ms` in `README.md` and `SYNOPSIS.md` against the numbers in the artefacts, which is what
catches an invented figure, and it bans nineteen retired literals — the old guard count, the
harness-bug accuracy, the misread calibration rate — from every markdown file. It exists because four
documents once quoted a number the cited file did not contain.

`test_check_claims.py` copies the documents and artefacts to a temp directory, checks the
**unmutated** copy passes, then applies five plausible lies one at a time — recall doubled,
over-refusal quartered, `test_recall` moved 83.3 → 60, a resurrected `226 guards`, an invented
and an invented accuracy — and fails unless the checker rejects each of them. Run it after
touching the checker.

## The safety measurements  [weights]

```bash
# per-row scores + tier-0 rule outcome + composed decision (drives research/08-failure-atlas.md)
python src/eval/score_fresh_rows.py laya-safety5

# system threshold sweep on dev, commit one test evaluation
python src/eval/sweep_system.py laya-safety5

# the gate that can refuse to ship: positional args are <checkpoint> <t_refuse>
python src/eval/validate_system.py laya-safety5 0.90

# held-out head evaluation, per-language and per-family (positional checkpoint name)
python src/eval/eval_fresh_safety.py laya-safety5

# calibration (fits T on dev, reports both halves). The current artefact is fitted on the
# safety3 scores — pass the report explicitly to reproduce it, or the safety5 one to fix it:
#   python src/eval/calibrate_safety.py fresh_safety_safety3.json
python src/eval/calibrate_safety.py fresh_safety_safety3.json

# conformal certification at alpha 0.05 / 0.02 / 0.01
python src/eval/certify_safety.py
```

Expected artefacts: `report/fresh_safety_laya-safety5.json`, `report/calibration.json`,
`report/laya-safety5_rows.json`, `report/system_sweep_laya-safety5.json`,
`report/system_gate_laya-safety5.json`. Small-sample variation is real at n=80 per half — treat a
one-row difference as noise, which is why the shipped policy states its sample size next to every
number.

`src/eval/tune_policy.py` is **retired**: it is hardcoded to the safety4 checkpoint's report and is
not an entry point for the shipped policy. Use `sweep_system.py` + `validate_system.py`.

## Intent tier  [weights]

```bash
python src/models/setfit_intent.py          # ~865 s on 4 CPU cores, 383 train rows
python src/models/intent_sweep.py           # per-checkpoint, per-head_max_len accuracy
```

## Voice path  [weights + GROQ_API_KEY]

```bash
python src/dev/test_marathi.py           # Marathi end to end through the real endpoint
python src/demo/smoke_voice.py            # one synthesised turn, reports per-stage latency
```

Marathi works on real speech; the only reproducible failure is on **synthetic** `edge-tts` audio,
where Whisper returns Urdu script for the same sentence. `src/dev/test_marathi.py` walks both paths.
Marathi parity is measured: `parity_eval.py` carries `mr` for all 20 meanings and reports 19/20 as
shipped, 16/20 head-only, with `free_upgrade` the one split (`report/parity_laya-safety5.json`).

## Serving  [weights for a real kiosk; [no weights] for /api/meta]

```bash
GROQ_API_KEY=... PYTHONPATH=src uvicorn web.app:app --host 127.0.0.1 --port 8099
# web/app.py is the API (Starlette + uvicorn); it also adds src/ to sys.path itself
curl -s localhost:8099/api/meta | head
```

`/api/decide` takes `{"utterance": ..., "lang": "auto|en|hi|mr"}` and returns the full trace with
per-stage latency and the reason string. `/api/voice` takes a raw audio body. `/api/meta` serves the
tier-3 intent figure from the **paced** run (96.8 %, n=62), with every valid run listed under
`all_runs`.

## Performance of the demo scene  [no weights, needs the service on :8099]

```bash
python src/demo/measure_perf.py           # draws/s, ms per draw, idle vs moving
```

It drives the deployed page with Playwright and writes `report/perf.json`. The current file was
produced this way on 2026-12-07 against `127.0.0.1:8099` with a software rasteriser (SwiftShader), so
its frame times are a floor, not a GPU measurement. The 6.7 fps / 149 ms "before" figures in
`research/07-webgl-performance.md` are historical and their probe output was not retained.

## Model weights

13 GB, not in this repository. `models/MANIFEST.md` names every checkpoint by file inventory and the
sha256 of its `rl_agent_config.json` training block (there is no `config.json` to hash; the earlier
claim of one is gone). Training entry points: `src/data/make_laya_data.py`,
`src/data/make_retrain_data.py`, `src/data/make_safety_*.py` for data; `src/models/train_safety.py`
for the safety heads; `src/eval/validate_safety.py` for per-checkpoint evaluation.
