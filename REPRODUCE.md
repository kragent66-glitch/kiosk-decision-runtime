# Reproduce

Everything quoted in the README comes from one of these commands. Order matters only where noted.

## Environment

CPU-only, 4 cores, no GPU. Python 3.11.

```bash
python -m venv .venv && . .venv/bin/activate
pip install torch --index-url https://download.pytorch.org/whl/cpu
pip install transformers sentence-transformers setfit vegaml laya fastapi uvicorn httpx \
            faster-whisper piper-tts edge-tts numpy scikit-learn
```

Groq key for ASR and tier 3: export `GROQ_API_KEY` (never committed). The browser demo is not in
this repository.

## Rules and the shipped policy

```bash
python src/runtime/guards.py                 # prints the audit: families, patterns, allow intents
cat report/policy.json               # the shipped operating point and its acceptance results
```

## The safety measurements

```bash
# system threshold sweep on dev, commit one test evaluation
python src/eval/sweep_system.py --head laya-safety5

# the gate that can refuse to ship
python src/eval/validate_system.py --head laya-safety5 --t-refuse 0.90

# held-out head evaluation, per-language and per-family
python src/eval/eval_fresh_safety.py --checkpoint models/laya-safety5

# calibration (fits T on dev, reports both halves)
python src/eval/calibrate_safety.py

# conformal certification at alpha 0.05 / 0.02 / 0.01
python src/eval/certify_safety.py
```

Expected: `report/fresh_safety_laya-safety5.json`, `report/calibration.json`,
`report/system_sweep_laya-safety5.json`, `report/system_gate_laya-safety5.json`. Small-sample
variation is real at n=80 per half — treat a one-row difference as noise, which is why the shipped
policy states its sample size next to every number.

## Intent tier

```bash
python src/models/setfit_intent.py          # ~865 s on 4 CPU cores, 383 train rows
python src/models/intent_sweep.py           # per-checkpoint, per-head_max_len accuracy
```

## Voice path

```bash
python src/dev/test_marathi.py           # Marathi end to end through the real endpoint
python src/demo/smoke_voice.py            # one synthesised turn, reports per-stage latency
```

The Marathi capture-path defect documented in README §8 reproduces through the browser path only; the
same WAV posted directly to `/api/voice` is transcribed correctly.

## Serving

```bash
GROQ_API_KEY=... PYTHONPATH=src uvicorn web.app:app --host 127.0.0.1 --port 8099
# web/app.py is the API; it also adds src/ to sys.path itself, so PYTHONPATH is belt and braces
curl -s localhost:8099/api/meta | head
```

`/api/decide` takes `{"utterance": ..., "lang": "auto|en|hi|mr"}` and returns the full trace with
per-stage latency and the reason string. `/api/voice` takes a raw audio body.

## Performance of the demo scene

```bash
python src/demo/measure_perf.py           # draws/s, ms per draw, idle vs moving
```

The browser itself is not shipped, so this measures the deployed instance if you have it; the
methodology and the numbers are in `report/perf.json`.

## Model weights

13 GB, not in this repository. `models/MANIFEST.md` names every checkpoint by file inventory and
`config.json` hash. Training entry points: `src/data/make_laya_data.py`, `src/data/make_retrain_data.py`,
`src/make_safety_*.py` for data; `src/eval/validate_safety.py` and `src/eval/tune_policy.py` for evaluation.
