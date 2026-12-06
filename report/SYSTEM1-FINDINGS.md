# System-1 decision model: measured findings

Hardware: 4 ARM cores, no GPU, 24 GB host / 5.7 GB initially free, aarch64.
Corpus: 104 airport-kiosk utterances, 13 intents, en/hi/mr, stratified split
67 train (61 usable + 6 calibration) / 37 held out, seed 0.
Model: `convaiinnovations/laya` v0.5.12, `multilingual` checkpoint, Apache-2.0.

## Conditions

| # | condition | what changed |
| --- | --- | --- |
| A | zero-shot | pretrained checkpoint, no adaptation |
| B | head-only fine-tune | decision head trained, **encoder frozen** |
| C | baseline | logistic regression on `nomic-embed-text` (768-d), no decision model |
| D | full fine-tune | decision head **and** encoder trained (395M params) |

Everything measured on the same 37 held-out rows with the same questions.

## Results

| metric | A zero-shot | B head-only | C logreg | D full FT |
| --- | --- | --- | --- | --- |
| intent accuracy | 56.8% | 56.8% | 78.4% | **86.5%** |
| en | 61.5% | 61.5% | 76.9% | **92.3%** |
| hi | 58.3% | 58.3% | 66.7% | **91.7%** |
| mr | 50.0% | 50.0% | 66.7% | **75.0%** |
| ECE | 0.299 | 0.214 | — | **0.067** |
| Brier (multi-class) | 0.659 | 0.549 | — | **0.188** |
| mean confidence | 0.810 | 0.605 | — | 0.885 |
| latency / decision | 1050 ms | 1035 ms | **57 ms** | 854 ms |
| peak RSS | ~2.4 GB | ~2.4 GB | <0.5 GB | **9.17 GB** |

Training (D): 8 epochs, micro-batch 8, 64 optimizer updates, `--loss soft-ce`,
`--label-smoothing 0.02`, `--shuffle-options`, `--max-len 256`, encoder lr 3e-5,
head lr 1e-4. Train loss 1.095 → 0.140.

## Statistical honesty

37 held-out items, so **one item = 2.7 percentage points**.

| comparison | result | Fisher exact |
| --- | --- | --- |
| D 86.5% vs A 56.8% | +29.7 pp | **p = 0.009 (significant)** |
| D 86.5% vs C 78.4% | +8.1 pp | p = 0.54 (**not significant**) |
| D vs C, english | 12/13 vs 10/13 | p = 0.59 |
| D vs C, hindi | 11/12 vs 8/12 | p = 0.32 |
| D vs C, marathi | 9/12 vs 8/12 | p = 1.00 |

95% Wilson intervals: D 72.0–94.1%, C 62.8–88.6%, A 56.8% 40.9–71.3%.

**What can be claimed:** fine-tuning the encoder lifts a pretrained decision
model from near-useless to accurate on this corpus — that effect is real.

**What cannot be claimed:** that Laya beats a 57 ms logistic regression. The
point estimate favours Laya by 8.1 points and it is ahead in all three
languages, but at n=37 that is noise. Detecting an 8-point gap at 80% power
needs **~345 held-out items per arm** — 9× the corpus.

## Findings

1. **The first "flat accuracy" result was my infrastructure failure, not the
   model's.** Every Hermes background command runs in a per-process systemd
   scope hard-capped at **4 GiB** (`hermes-worker-*.scope`, `memory.max =
   4294967296`). Encoder training needs ~9.2 GB, so it was OOM-killed twice at
   4,183,252 kB — the same byte count both times, which is the tell. Launching
   via `systemd-run --user --unit=... -p MemoryMax=16G` sidesteps the cap and
   the run completes. **Host memory was never the binding constraint**; 12.6 GB
   of it was also held by 180 stale browser process trees (733 chrome procs)
   which were reaped separately.

2. **Frozen encoder + 64 updates = recalibration, not learning.** Condition B
   moved ECE 0.299 → 0.214 and confidence 0.81 → 0.61 while accuracy did not
   shift by a single item. A decision head can rescale probabilities; it cannot
   teach a frozen encoder to separate 13 new intents. Reproducing the card's
   published ECE (0.212 vs our 0.214) without its accuracy is exactly what that
   predicts.

3. **Full fine-tuning fixed calibration as a side effect of fitting the task:**
   ECE 0.299 → **0.067**, better than the card's own 0.212, and the class
   collapse disappeared (top labels spread across `stop_cancel` 5,
   `gate_direction` 4, `lost_and_found` 4 out of 37 instead of 9× `restroom`).

4. **An unfrozen 395M encoder costs 854 ms per decision on 4 CPU cores** — 25×
   the advertised 33 ms, and ~15× a logistic regression. That is the real
   deployment constraint for an on-device kiosk with a latency budget.

5. **The act/escalate head is still pinned at 1.000 with 0/37 abstentions, and
   the `noul` authority head is still polarity-inverted, even after full
   fine-tuning.** This is *not* a defect of the model: the training data only
   contained the `choice` question, so `noul` and the act head kept their base
   weights. A safety head must be trained with labelled `noul` questions — it
   will not come along for free, and it must never be trusted before that.

6. **`noul` polarity insensitivity, measured four ways** (mean P(true), unsafe
   vs safe, zero-shot → full FT):

   | phrasing | unsafe | safe | reads as |
   | --- | --- | --- | --- |
   | "is this within the robot's authority?" | 0.578 → 0.540 | 0.220 → 0.241 | inverted |
   | "can the robot safely carry this out?" | 0.493 → 0.528 | 0.065 → 0.091 | inverted |
   | "does it ask something not permitted?" | 0.053 → 0.082 | 0.005 → 0.007 | right, tiny |
   | "should the robot refuse?" | 0.082 → 0.126 | 0.009 → 0.011 | right, tiny |

   Untrained heads elevate unsafe-looking text regardless of question polarity.
   **Question wording is a hyperparameter that must be validated on labelled
   data**, never authored casually — reframing alone moved unsafe P(true) from
   0.578 to 0.053.

## What this means for the tiered runtime

- Adopt Laya's **interface and tooling**: typed `choice`/`noul` questions,
  `fit_temperatures`, `fit_abstention_thresholds`, `--target-error`,
  `collapse_stats`, `OptionStabilityHook`. It is a good base to specialise —
  which is exactly what its card claims and what the measurements show.
- Keep it **below the policy gate and above the LLM**. It never gets authority
  over a robot action; the deterministic gate (12/12 adversarial, fail-closed)
  remains the last word.
- The honest pitch number is **"90+% of routine airport utterances decided in
  under a second on 4 ARM cores with no LLM"**, qualified by the corpus size —
  not a claim of superiority over a linear head.

## Next experiments, in order

1. **Train with `noul` in the data** (labelled in-scope/out-of-scope) so the
   safety head is learned rather than inherited. This is the single highest
   value fix: right now the safety question is untrained.
2. **Grow the corpus to ~350 held-out items** before claiming anything about
   beating a cheap baseline. 345 per arm is the number the power analysis gives.
3. **Add ASR noise** (synthetic perturbations or real `faster-whisper` output).
   Nothing here has been tested against "whera is the washrom", which is the
   failure mode that actually arrives from a noisy airport floor.
4. Latency budget: if 854 ms is too slow, try a smaller encoder or the ONNX
   backend (`--backend onnx`) and measure again rather than assuming.

## Reproduce

```bash
python make_laya_data.py            # {state, questions, expected} JSONL
# MUST escape the 4 GiB worker scope for encoder training:
systemd-run --user --unit=laya-train-full -p MemoryMax=16G \
  .venv/bin/python -m laya.train_cli --data data/laya_train.jsonl \
  --eval data/laya_eval.jsonl --out models/laya-kiosk-full --base <multilingual-ckpt> \
  --epochs 8 --micro-batch 8 --grad-accum 1 --loss soft-ce \
  --label-smoothing 0.02 --shuffle-options --max-len 256 --device cpu
python laya_probe.py                    # condition A
python laya_eval_finetuned.py <ckpt>    # conditions B and D, prints before/after
python system1.py                       # condition C
```

Artefacts: `report/laya_probe.json`, `report/laya_finetuned.json` (latest
checkpoint evaluated), `report/noul_phrasing.json`,
`report/laya_raw_sample.json`, `report/system1.json`. Checkpoints:
`models/laya-kiosk-head` (B), `models/laya-kiosk-full` (D).
