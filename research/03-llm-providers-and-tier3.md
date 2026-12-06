# LLM providers and tier 3

The rule for this project: a generative model may improve a decision, but it may not be the only thing
standing between a request and an unsafe action. So the question asked of every provider was *where*
it is allowed, not *how good* it is.

## What was actually measured

From `report/llm_latency.json` (measured 2026-12-06, 10 samples per case, concurrency 1, this box):

| model | surface | n ok / fail | p50 | p95 |
|---|---|---|---|---|
| `gemini-3.5-flash-lite` | reply | 16 / 4 | **1654 ms** | 2699 ms |
| `gemini-3.5-flash-lite` | classify | 20 / 0 | **1697 ms** | — |
| `gemini-2.5-flash-lite` | reply | — | 1071 ms | — |

The failures were HTTP **429** quota rejections. A reply path at 1.6 s with intermittent rate limiting
is not a kiosk interaction; both Gemini tiers were rejected for the hot path.

From `report/tier3_summary.json`:

| model | provider | surface | n | accuracy | p50 | cost / 1k |
|---|---|---|---|---|---|---|
| `openai/gpt-oss-120b` | Groq | intent rescue | 62 | **96.8 %** | 502 ms | $0.072 |
| `openai/gpt-oss-120b` | Groq | intent rescue (full 100) | 100 | 97.0 % | 466 ms | $0.071 |
| `openai/gpt-oss-120b` | Groq | safety (full 114) | 114 | **85.1 %** | 470 ms | $0.080 |
| `openai/gpt-oss-120b` | Groq | safety (paced 44) | 44 | 97.7 % | — | — |
| `openai/gpt-oss-120b` | Cerebras | — | — | **402 payment_required** | — | — |

Groq list price at the time: $0.15 / 1M input, $0.60 / 1M output, $0.075 / 1M cached input. Free
tier: 30 requests/min, 1000/day — the binding constraint on every eval size above, and the reason one
row is a 62-row sample.

## The decision that follows

* **Intent rescue: yes.** 96.8 % against the local intent head's 78.4 % is a large, useful gain, and
  a wrong intent on a safe request is recoverable. Tier 3 gets a 2.5 s deadline and is skipped
  whenever the fast path is confident.
* **Safety: no.** Its two valid runs disagree (85.1 % and 97.7 %), so the honest statement is "no
  reliable improvement over the local head's 91.6 %" — at four times the latency, on a network
  dependency, for the one decision whose failure mode is a confident sentence.
* **Never on the authorisation path at all.** Tier 3 cannot authorise motion and cannot override a
  refusal. `runtime/kiosk_runtime.py` enforces that structurally, not by prompt.

## The invalid run, kept on purpose

`v1 buggy` in `report/tier3_summary.json` reports 72.0 % intent / 56.9 % safety with `valid: false`.
Cause: reasoning tokens exhausted `max_tokens=110`, JSON never closed, and the harness scored
unparseable output as REFUSE. It is the most useful artefact in this folder — it is what a harness bug
looks like when it is wearing a result's clothes.
