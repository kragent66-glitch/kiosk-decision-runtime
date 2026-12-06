# 03 · LLM providers: what we measured, what it cost, and where the cloud is allowed

Three different jobs were being asked of cloud LLMs, and conflating them is how a demo becomes an
architecture mistake. Separated, the answers diverge sharply.

| job | needs | verdict |
|---|---|---|
| **reply generation** — small talk, natural phrasing | personality, sub-second | rejected from the hot path: 1.1–1.7 s p50 with intermittent 429s |
| **intent rescue** — name the action when the local head hedges | accuracy above the local head, bounded latency | **adopted**, 96.8 % at ~500 ms, inside a 2.5 s deadline |
| **safety** — should the robot act at all | must not fail, must be local | banned by design, see §4 |

## 1. The measurements

`report/llm_latency.json` — 10 samples per case, concurrency 1, measured 2026-12-06 on this box:

| model | surface | ok / fail | p50 | p95 | notes |
|---|---|---|---|---|---|
| `gemini-3.5-flash-lite` | reply | 16 / 4 | **1654 ms** | 2699 ms | failures were HTTP 429 |
| `gemini-3.5-flash-lite` | classify | 20 / 0 | **1697 ms** | — | |
| `gemini-2.5-flash-lite` | reply | — | 1071 ms | — | |

A conversational reply at 1.6 s is a robot that feels broken; one that 20 % of the time returns nothing
is a robot that *is* broken. Neither Gemini tier is on the hot path.

`report/tier3_summary.json` — `openai/gpt-oss-120b`:

| run | surface | n | accuracy | p50 total | cost / 1k calls |
|---|---|---|---|---|---|
| paced sample | intent | 62 | **96.8 %** | 502 ms | $0.072 |
| full set | intent | 100 | 97.0 % | 466 ms | $0.071 |
| full set | safety | 114 | **85.1 %** | 470 ms | $0.080 |
| paced sample | safety | 44 | 97.7 % | — | — |
| first run | both | 118 / 137 | 72.0 / 56.9 | — | **invalid**, see §5 |

Providers: Groq served it at **465.5 ms** first-token p50 on the valid full-set run
(`report/tier3_summary.json`), 131 K context. Cerebras returned **402
payment_required** — no credit on the account, which is worth writing down because it is the difference
between a plan and a provider that works. Groq list price: $0.15 / 1M in, $0.60 / 1M out, $0.075 / 1M
cached. Free tier: 30 req/min, 1000 req/day.

Those free-tier limits are not a footnote — they set the sample sizes. Running two evals concurrently
split the quota and produced 46 errors on 114 rows; the paced run is the one quoted.

## 2. What it costs per thousand turns

Assume 20 % of turns escalate (the measured share of intent confidence below 0.5 is 10 %, so 20 % is a
conservative planning figure): **$0.014 per 1000 turns**. At an airport kiosk handling 3,000
interactions a day that is under five cents a day. Cost was never the constraint; latency and the
network dependency were, and they are what the design is organised around.

## 3. The provider chain, and the failure ladder

`src/runtime/llm_tier3.py` routes one call through a chain — omniroute, then Nous, then direct Groq —
with a cache keyed on the prompt, and a per-call deadline (`budget_s`, default 4.0 for evaluation,
2.5 s in the live gate because a live turn has a human waiting in front of it).

Failure behaviour, in order:

1. Provider error or timeout → next provider in the chain, sharing **one** deadline, not one each.
2. Chain exhausted → an error the gate handles as *no rescue*, which resolves to ASK, never to ALLOW.
3. Cached hit → no call at all.

That ordering matters: the worst outcome of the tier-3 path is a clarifying question. There is no code
path where a tier-3 failure produces an action.

## 4. Why safety is not a cloud call

Two valid runs of the same model on the same task disagree: **85.1 % (n=114)** and **97.7 % (n=44)**,
against a local head at 91.6 %. A reviewer can pick whichever number suits their argument, which is the
definition of a result that is not yet a result. Add 4× the latency, a per-call cost and a network
dependency, on the one decision whose failure mode is a confident sentence, and the answer is no at any
of those three accuracies.

## 5. The invalid run, and the harness rule it produced

The first evaluation reported intent 72.0 % / safety 56.9 %. The cause was ours: `max_tokens=110`
exhausted the reasoning budget, the JSON never closed, and the harness **scored unparseable output as
REFUSE**. The model was fine; the scorer was broken.

Rule adopted, and applied everywhere afterwards: *if a failure is scored as a prediction, the score
measures the harness.* The invalid run is stored in `report/tier3_summary.json` with `valid: false` and
the reason, next to the valid ones, because deleting it would delete the evidence that we check.

## 6. Provider reality in December 2026, for whoever does this next

* Free tiers are for evaluation, not for demos with an audience. Pacing is a design input.
* Check the account before the benchmark: a 402 caught in ten seconds saves an hour of tuning.
* Latency claims need the surface attached — the same model answered `classify` at 1697 ms and
  `intent rescue` at 466 ms, because the output lengths differ by an order of magnitude.
