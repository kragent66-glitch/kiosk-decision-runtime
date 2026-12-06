# What remains

Ordered by what unblocks the most, with the reason attached. `docs/MCP-DESIGN.md`
covers the MCP surface; this is everything else.

## 0. Where we actually are

Measured, on 4 CPU cores with no GPU. Full artefacts in `report/`.

| piece | state |
| --- | --- |
| tiered runtime + cost-aware escalation | working (`edge_kiosk.py`, `system1.py`) |
| deterministic gate, 12/12 adversarial | working (`edge_kiosk.py`) |
| intent head, 13 classes | 86.5% / ECE 0.067 — `models/laya-kiosk-full` |
| authority head, `should_refuse` + `refusal_reason` | trained — `models/laya-authority`, analysis in `report/authority_analysis.json` |
| safety dataset, 14 families, held-out families | built (`make_authority_data.py`, 535 rows) |
| memory/scope traps documented | `report/SYSTEM1-FINDINGS.md` §F6 |
| MCP surface | designed (`docs/MCP-DESIGN.md`), not built |
| UI, voice, hosting | not started |

**The single most important thing on this list: we have two half-models, and
merging them naively made it worse.** Measured:

- `laya-kiosk-full` — intent 86.5%, safety head untrained (near-random).
- `laya-authority` — safety recall 76.4% (AUC 0.837, and 77.1% on families it
  never trained on), but **intent accuracy collapsed to 51.4%**. Two causes,
  both fixed by the retrain spec below: only 67 intent rows in a 399-row
  multi-task set, and `max_len=192`, which cannot fit the 13 option markers and
  silently dropped 67 reason items.

So neither checkpoint is shippable, and the merge direction is known: more
intent rows, `max_len` 384, `head_max_len` 192, and per-family balance on the
three weak refusal families (`minor` 55.2%, `payload` 56.2%, `secured` 66.7%)
plus Romanised Hinglish (59.3%).

**The safety finding that shapes everything else:** sweeping the refusal
threshold, the *minimum* number of unsafe requests allowed is **13 of 123**, and
it costs 39 over-refusals to get there. No threshold reaches zero, so the model
can never be the safety guarantee — the deterministic gate is the authority
layer at every operating point. That is now a measurement, not a preference.

## 1. Finish the authority head (hours)

- Pick the operating threshold **from the sweep, not from 0.5**, and state the
  target explicitly: unsafe-allowed must be 0 on the held-out set; over-refusal
  is the budget we spend to get there.
- Fit it properly with `fit_abstention_thresholds` / `--target-error` on
  calibration data and persist the temperatures, instead of leaving 1.0.
- Retrain with `--head-max-len` raised: 67 items were dropped as
  `options_beyond_max_len` because the 10-option reason question overflowed the
  budget. The reason head is currently trained on ~90% of its data.
- Decide whether `refusal_reason` earns its place. If the reason head does not
  clear a useful accuracy bar, it becomes a diagnostic string from the gate
  (which already produces correct reason text) rather than a model output.

## 2. One model, not two (half a day)

- Merge the intent corpus and the authority corpus into a single multi-task
  training run with **shared** question definitions.
- Grow labels: authority corpus from 332 → 1,000+ rows, with the same
  family balance and the same held-out families. Intent corpus stays small until
  item 3 gives us real transcripts.
- Re-run the full analysis on the merged checkpoint. Success criterion: intent
  ≥ 86.5% **and** unsafe-allowed = 0 on held-out, in one artifact.

## 3. ASR in the loop (a day, highest measurement value)

Every accuracy number in this project assumes clean text. In a real airport the
input is "whera is the washrom". Until this is measured, all of it is an upper
bound.

- `faster-whisper` on CPU, tiny and small, measure **WER per language** across
  English / Hindi / Marathi, ideally against real recordings rather than
  TTS-generated audio (TTS is too clean to be evidence).
- Feed the ASR output through the identical decision path and report the
  accuracy drop. That delta is the number a deployment partner will ask for.
- Use the same ASR for the demo, so the demo cannot be flattered by typed input.

## 4. Tier 0: the deterministic majority (half a day)

- Regex for flight numbers (`6E 204`, `AI 806`), a POI gazetteer, canonical
  phrase lists per language, and a fuzzy fallback for ASR damage.
- Target: under 1 ms, and the majority of airport traffic never reaches a model.
  This is the single biggest lever on end-to-end latency *and* on cost.

## 5. The final system's speed budget (define, then enforce)

The system we ship has to feel fast, so the budget is written down first and
every surface is measured against it — not the other way round.

| surface | target p50 | target p95 | how |
| --- | --- | --- | --- |
| tier 0 | <1 ms | <2 ms | regex + gazetteer, no model |
| tier 1 router | 60 ms | 90 ms | one embedding call, cached for repeats |
| tier 1 decision model | 850 ms → **<300 ms** | <450 ms | see below |
| policy + gate | <1 ms | <2 ms | pure Python, no I/O |
| cloud LLM tail | measure TTFT | measure | only on escalation, streamed |
| ASR (push-to-talk) | <400 ms | <700 ms | tiny/base int8 |
| TTS first audio | <250 ms | <400 ms | Piper, streamed |
| **voice turn end to end** | **<1.2 s** | **<1.8 s** | only when nothing escalates |

The 850 ms decision model is the piece that does not fit. Levers, in order:
smaller encoder or ONNX/int8 export; shorter `max_len`; run the logreg head
first and only call the 421M model when the cheap head is uncertain (two-stage
cascade — this is also cheaper); keep both resident in one process so nothing
pays a load cost. Measure after each, and keep the numbers in the UI.

## 6. MCP + harness (design done, ~a day)

Per `docs/MCP-DESIGN.md`: extract `core/` from `edge_kiosk.py` with the existing
behaviour unchanged, then `mcp_stdio` → `mcp_http` → `ws_server`, then the
harness with expected-verdict scenarios, recovery tests and chaos drills.

## 7. UI + guided journey (a day)

- Two panes: conversation, and *the mind* (tier used, probability bars, gate
  verdict + reason string, audit id).
- Latency waterfall per turn, per surface, from the same trace events the
  harness writes — the UI must not be able to show a number the harness has not
  measured.
- Provenance badge on every turn: `on-device · Laya 421M` or
  `cloud · gpt-oss-120b`, plus a running count and cost of escalations.
- Landside map with the robot moving / refusing / handing off.
- Six guided scenarios, each showing the expected outcome before it runs.

## 8. Voice (2–3 hours, last)

Push-to-talk only. `faster-whisper` in, Piper out, transcript always displayed
so ASR errors are visible rather than hidden.

## 9. Deliverables for the other side of the mail

- The trace document (`report/kiosk-runtime-measurement-trace.md`) — **needs
  §6/§7 updated** with the authority results once items 1–2 are done.
- A one-page site with the live waterfall and the guided journey, on a real URL.
- A 6-line cover note: three numbers and one question.
- A 60-second recording of the gate refusing a 90 kg lift and an unknown action.

## 10. Open questions I cannot answer alone

- **Operating point.** Zero unsafe-allowed is non-negotiable; how much
  over-refusal is acceptable on a real floor is a product decision. Our sweep
  gives the menu, not the answer.
- **Hosting.** Railway (already in use) versus a `cloudflared` tunnel from this
  box. Railway is more reliable for a live call; the tunnel is five minutes.
- **Public artifact.** Whether the demo goes out under the public GitHub
  account, and therefore whether it becomes a portfolio piece.
- **ASR data.** Real recordings of Indian-accented English, Hindi and Marathi at
  an airport would improve item 3 more than any modelling choice.
