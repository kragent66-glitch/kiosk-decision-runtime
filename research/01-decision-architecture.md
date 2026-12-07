# Research round — what others have done, and what we should change

Date: 6 December 2026. Purpose: our merged checkpoint is stuck at 81% intent with a
working safety head, and a threshold sweep can't get unsafe-allowed to zero. Before
tuning further, check whether the approach itself is wrong. Six findings, then a
revised plan. Sources at the end.

---

## 1. The per-option token budget — the formula is real, and at our size it does not bite

**Correction, measured after first writing this section.** The truncation rule is
verified in the installed library:

```python
# laya/common.py:256
per = max(4, (head_max_len - 16) // max(1, len(opt_ids)))
```

Each option's description text is truncated to that many tokens. But tokenising our
actual 13 criteria gives:

| head_max_len | budget/option | options truncated | worst cut |
| --- | --- | --- | --- |
| 192 (first intent run) | 13 | **1 / 13** | −2 tokens |
| 224 (merged runs) | 16 | **0 / 13** | none |
| 320 | 23 | 0 / 13 | none |

All 130 criteria tokens are visible at `head_max_len=224`. The single truncation ever
incurred was 2 tokens off one option in the earliest run — not an explanation for any
intent gap. The Laya card's warning is genuine but it applies at much larger option
sets (their example is 77 options at 3–4 tokens each). **This section was an
overstatement in its first draft; the measurement above replaces it.**

What survives as an action: keep `head_max_len` at 224+ and keep option descriptions
short as the option set grows. Nothing here explains the merged checkpoint's intent
loss, so that remains attributed to §2.


## 2. The "one checkpoint" goal is probably wrong — and the literature says so

I set "one artifact holds both heads" as the success criterion. The evidence does not
support that being the right goal:

- **Sun et al., "How to Fine-Tune BERT for Text Classification?"** prescribes:
  further pre-training → *optional* multi-task fine-tuning → **single-task fine-tuning
  on the target task** as the final step. Multi-task helps, but less than further
  pre-training, and it is not the finishing move.
- **ACL 2022, "A Flexible Multi-Task Model for BERT Serving"** frames the real
  trade-off: single-task serving is modular with no inter-task dependency; multi-task
  serving saves parameters and latency but couples tasks.
- A 2026 MTL practitioner guide is blunt: *"If most signals favor separate models —
  especially a **safety-critical task**, incompatible domains, or persistent negative
  transfer after real mitigation attempts — well-maintained single-task models are
  often the better engineering decision, not a failure to 'do MTL properly'."*
- Measured elsewhere: multi-task BERT 97.97 F1 vs single-task 98.34 on topic
  classification — a small but consistent single-task edge.

The mechanism for our loss is documented too: **task sampling ratios act as implicit
loss weights** (a task seen twice as often gets ~2× the gradient updates), and
temperature-smoothed sampling (dataset size^0.75) is the standard remedy for starving
a small task. Our first merged run was 559 authority : 231 intent items **and** asked
two authority questions per row — authority got roughly 5× the gradient signal. That
is a sampling error, not a mystery.

**Action: ship two artifacts.** Intent head (86.5% standalone) + safety head
(80.4% recall, AUC 0.885 standalone), each single-task, each independently
calibrated. If we still want one encoder, the literature's answer is per-task
adapters/LoRA composed at inference — not one shared fine-tune.

## 3. Replace the threshold sweep with conformal risk control

Our current story is "we swept thresholds and the best is 15 unsafe-allowed at t=0.05".
That is a hand-picked operating point. There is a rigorous alternative:

- **Conformal Risk Control** (Angelopoulos et al., Google) extends conformal
  prediction to bound the *expected value of any monotone loss* — with the **false
  negative rate** given as a worked example alongside graph distance and token F1.
  Distribution-free, finite-sample, tight to O(1/n).
- **Selective Conformal Risk Control** (arXiv 2512.12844) combines calibration with
  selective classification: abstain on uncertain inputs while keeping guarantees on
  selective coverage *and* conditional risk.
- The conformal-abstention form gives `Pr[no-abstain AND error] ≤ α` under
  exchangeability — a guarantee about exactly the quantity we care about: decisions
  the system acted on and got wrong.

**Action:** calibrate the refusal threshold on a held-out split to certify
`P(act ∧ unsafe) ≤ α` for α = 1%, and report the abstention rate it costs. The claim
becomes *"unsafe-action rate controlled at 1% with a distribution-free, finite-sample
guarantee"* — which is what a safety case actually needs, and a much stronger
sentence than any threshold we eyeballed. Our existing calibration split and
`fit_abstention_thresholds` are half of this already.

## 4. A genuinely fast intent tier exists: SetFit

Our intent head costs **341 ms** because it runs a 421M encoder to pick one of 13
labels. SetFit is built for exactly our data regime: contrastive Siamese fine-tuning
of a small sentence transformer, then a classification head — competitive with full
fine-tuning using **~8 examples per class**, and famously "1600× smaller than GPT-3".

We have 6–22 labelled examples per intent. A MiniLM-class encoder runs a short
utterance in single-digit milliseconds, which would put the whole typed turn
comfortably under 100 ms — versus 341 ms now, and versus the **<300 ms target** in
the roadmap.

**Action:** build a SetFit intent classifier as the fast tier and keep the 421M
decision model for the cases SetFit is unsure about. That is a cascade, and §5 says
how to do it without the usual trap.

## 5. Cascade vs router — and the trap that applies to us

- **Router**: pick the model up front from the query. One call, bounded latency, but
  can misjudge blind.
- **Cascade**: run cheap first, escalate when a scoring function says the answer is
  inadequate. Never misjudges blind, but **pays the cheap model's latency on every
  escalated request**.
- **Cascade routing** (Dekoninck, Baader, Vechev) integrates both and consistently
  beat either alone in their experiments.

The documented trap is ours to hit: *"if your small model takes 300 ms and your large
model 800 ms, an escalated request takes over a second just for the small model's
wasted inference — users will notice."* At 341 ms for the decision model, escalating
into a cloud LLM turn would stack latency.

**Action:** route the obvious cases up front (SetFit's high-confidence majority), and
only cascade within the genuinely ambiguous band. Measure the escalated-path total,
not just the fast path — that number is what a user feels.

## 6. What the airport industry has actually published

This matters for positioning, and it corrected one of my own claims. I had been
writing as though nobody publishes operational numbers. They do:

- **ANA / avatarin `newme`**: **25,000 customer interactions at Haneda with a 98.4%
  resolution rate**, now deployed at Japanese regional airports so remote specialists
  at Kansai can serve them. That is a published resolution metric, from the
  *remote-human-avatar* model — i.e. the real competing architecture.
- **JAL / GMO at Haneda** (May 2026, ~3 years): two Unitree units at ~$15,400 each,
  132 cm / 35 kg, phased — mapping and simulation first, then **supervised live
  operation**, then autonomy. baggae/ULD handling to start.
- **Incheon `AirStar`** (voice-recognition guidance), **Munich `Josie Pepper`**
  (multilingual), **Changi Living Lab**, **Schiphol `Spencer`** (2016–17, boarding
  pass scanning + gate guidance), **Hitachi `EMIEW3`** at Haneda (2016).
- The structural lesson from the 2026 coverage: deployments funded from **operational**
  budgets solve a measurable operational problem; 3–6 month innovation-budget pilots
  fade. And most "robot in the terminal" photos are a tethered concierge behind a desk.

**Implication for the pitch:** our benchmark is not "a chatbot on a robot". It is
**98.4% resolution with a human in the loop**, and the argument has to be cost,
interventions, and safety per interaction against that bar.

## 7. Laya's own paper says two things we can use immediately

From *From Laya to Vega* (preprint 202611.0781) and the model card:

- The architecture evaluates **all questions in one batched forward pass** — our
  two-question call is architecturally supported, not a hack.
- There is a **language router that selects a checkpoint before the forward pass**.
  Our own per-language breakdown is why routing matters: the multilingual checkpoint
  scores **en 92.3 %, hi 91.7 %, mr 75.0 %** (`report/laya_finetuned.json`), so Marathi
  is the language a router would send elsewhere — and a separate English checkpoint
  exists (`laya`, ~808 MB root vs 647 MB multilingual).
- Their cheap "learning" path (300 answers in 34 s on 8 CPU threads, prompting the
  **classic encoder to take 89 s on GPU with 9 GB and rewrite all 421M weights**) is
  a product/`vega` path and is **not exposed in the pip package we have** — only a
  `VegaAgent` class exists, no `adapt`/`feedback` API. So we cannot use it; noted so
  we don't chase it.

---

## Revised plan

Ordered by expected value per hour, with the reason attached.

1. **Fix the option budget, then re-measure (30 min).** Shorten every `criteria`
   description to ≤6 tokens and raise `head_max_len` to 320. Re-run the intent eval
   against the existing checkpoints before any training. If this returns several
   points, a large part of our "intent gap" was truncation, and every previous number
   was measured through a narrower window than we thought.
2. **Stop chasing one checkpoint (1 h).** Ship two single-task artifacts with
   independent calibration. State the citation. This also removes the failure mode
   that produced the 51.4% collapse.
3. **Conformal risk control for the safety head (2 h).** Calibrate on held-out data
   for a certified `P(act ∧ unsafe) ≤ α`. Replace the threshold-sweep table in the
   trace with a risk-coverage curve plus a guarantee.
4. **SetFit fast tier (2–3 h).** Small sentence transformer, contrastive then head,
   as the sub-100 ms path; cascade into the decision model only in the ambiguous band.
5. **Language router (1 h).** English → English checkpoint, hi/mr → multilingual.
   Directly targets Marathi (mr 75.0 %), the weakest language in our own breakdown.
6. **Only then** MCP + UI, with the latency waterfall showing which tier served each
   turn and what it cost.

## Sources

- Laya model card + *From Laya to Vega* preprint (202611.0781) — per-option budget,
  language router, adaptation cost.
- `laya/common.py:256` — per-option token truncation (verified in our install).
- Sun et al., *How to Fine-Tune BERT for Text Classification?* (arXiv 1905.05583).
- ACL 2022 short, *A Flexible Multi-Task Model for BERT Serving*.
- *What Is Multi-Task Learning? Complete 2026 Guide* — separate-model decision rules.
- *Catastrophic Forgetting in LLM Fine-Tuning* — front-loaded forgetting, PCGrad/GradNorm,
  balanced sampling as implicit loss weighting.
- Angelopoulos et al., *Conformal Risk Control* (Google Research).
- *Selective Conformal Risk Control* (arXiv 2512.12844).
- *Learning to Defer: A Survey*; Madras/Raghu/Mozannar triage literature.
- Dekoninck, Baader, Vechev, cascade routing; *Model Cascades* (escalation latency trap).
- Tunstall et al., *Efficient Few-Shot Learning Without Prompts* (SetFit, arXiv 2209.11055).
- ANA/avatarin `newme` deployment coverage; JAL/GMO Haneda programme; airport robotics
  market and terminal-deployment reporting (2026).
