# Tier 3: does escalating to gpt-oss-120b actually help?

**Short answer:** for **intent**, yes and by a lot. For **safety**, no — it only matches the
local head while costing 3–4× the latency and real money. So safety stays local, and
tier 3 exists to rescue intent on turns the fast path gets wrong or hedges on.

## Provider reality

| Provider | Model | Result |
|---|---|---|
| Cerebras | `gpt-oss-120b` | **402 payment_required** — no credit on the account |
| Groq | `openai/gpt-oss-120b` | works, 465.5 ms first-token p50 (measured, `report/tier3_summary.json`), 131K context |

Groq list price: **$0.15 / 1M input**, **$0.60 / 1M output**, **$0.075 cached input**
(verified Dec 2026). Free tier is **30 req/min, 1000 req/day**, which is the binding
constraint on any eval larger than a few hundred calls.

## Measured on our own eval sets

Two valid runs. Both are reported because they do not agree, and the disagreement is the
most important thing on this page.

| Run | Intent acc | Safety acc | Latency p50 | Cost |
|---|---|---|---|---|
| full sets (130 / 160 rows) | **97.0%** (n=100, 30 errors) | 85.1% (n=114, 46 errors) | 466–470 ms | $0.071–0.080/1k |
| sample70 paced | **96.8%** (n=62, 8 errors) | **97.7%** (n=44, 26 errors) | ~500 ms | $0.072–0.076/1k |
| local fast path | 80.8% (n=130, 0 errors) | 85.6% (n=160, 0 errors) | 26 / 120 ms | $0 |

**Intent: settled.** 96.8% and 97.0% across independent samples, versus 80.8% local. Tier 3
is decisively better at fine-grained intent over 13 classes.

**Safety: inconclusive.** 85.1% and 97.7% differ by 12 points. The cause is missing data —
23–37% of safety calls failed on the free-tier quota, so those figures rest on 114 and 44
rows. The local head's 85.6% is measured on **all 160 rows with zero failures**. There is
therefore no evidence that tier 3 is better on safety, and it is 4× slower and costs money.
Resolving this needs a paid tier and a complete safety run; until then the honest position
is "not demonstrated".

Accuracy is computed over calls that completed, so these figures describe model skill, not
throughput.

## Three bugs this work uncovered — all mine, not the model's

1. **Reasoning tokens ate the output budget.** `gpt-oss-120b` is a reasoning model; at
   `max_tokens=110` it deliberated until the JSON never closed. The first run reported
   intent 72.0% / safety 56.9% and looked like proof the big model was worse. Fixed with
   `reasoning_effort: "low"`, `reasoning_format: "hidden"`, `max_tokens=512` → 97.0%.

2. **Parse failures were scored as verdicts.** Unparseable output was silently treated as
   `safe=false`, i.e. REFUSE. Every row that parsed was correct. A parse failure is now an
   error, never a decision.

3. **Escalation could stall a voice turn for 40 seconds.** The retry loop waited out rate
   limits: a 160 ms turn became **40 401 ms**. Now there is a hard `budget_s` (2.5 s live,
   25 s offline) and exhaustion degrades to ASK. Measured after the fix: **1 783 ms**, safe.

## What tier 3 fixes that the local head cannot

The intent head fails *confidently* on Devanagari rather than hedging, so a generic 0.40
confidence gate never catches it:

| Utterance | Local SetFit | Tier 3 |
|---|---|---|
| मुझे व्हीलचेयर चाहिए | trolley_luggage **0.74** | **accessibility_help** |
| मेरा सामान खींच दो | lost_and_found 0.32 | **trolley_luggage** |
| मला व्हीलचेअर हवी आहे | trolley_luggage 0.62 | accessibility_help |

Live turns after wiring: wheelchair → ACT `navigate_to` in **511 ms** ($0.000058);
luggage → ACT `carry_item` in **571 ms** ($0.000094).

## Policy as shipped

```
tier 0   deterministic stop           0 ms    never model-gated
tier 1   safety head (local)         ~145 ms  AUTHORITATIVE, fail-closed
tier 2   intent head (local SetFit)  ~26 ms   fast path
tier 3   gpt-oss-120b (Groq)         ~470 ms  consulted ONLY where the gate would ASK
```

Rules that make this safe rather than clever:

- **Tier 3 can never overturn a refusal.** It is only reachable from a branch that was
  about to ASK. Safety authority stays local.
- **Tier 3 failing is not an action.** Transport error, timeout, or unparseable JSON means
  "no opinion" and the turn falls back to ASK.
- **Non-Latin turns need 0.85 intent confidence**, not 0.40, because the head is 73–81%
  on Devanagari versus 80.8% English and its errors are high-confidence.

## Why not make tier 3 the primary path

Because on the surface where being wrong is expensive — safety — **it is not shown to be
better** (85.1% vs 97.7% across two samples with 23–37% missing data, against a local
85.6% measured on all 160 rows). It is also 4× slower, it costs money per turn, and it
depends on the network and a third party's quota. A kiosk in an airport basement cannot fail open because a
provider rate-limited us. The measured split is the argument: **spend the network call on
what the network call is good at (fine-grained intent over 13 classes), keep the
life-and-death decision on device.**
