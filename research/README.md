# Research

What we looked up before committing to a design, what it said, and what changed as a result. Kept as
files next to the code they produced, not as an archive.

| # | File | Subject |
|---|---|---|
| 01 | `01-decision-architecture.md` | the big round: Laya's per-option budget, one-checkpoint-vs-many, conformal risk control, SetFit, cascade-vs-router, what airport deployments actually publish |
| 02 | `02-evaluation-methodology.md` | how the eval sets were built and defended: splits, leakage discipline, sample sizes, confidence intervals, gates, and the two ways we nearly fooled ourselves |
| 03 | `03-llm-providers-and-tier3.md` | which providers and models were measured, what they cost, why tier 3 rescues intent and is banned from safety |
| 04 | `04-asr-and-tts.md` | ASR configuration testing, TTS voice selection across three languages, and the capture defect |
| 05 | `05-mcp-and-agent-surface.md` | the MCP spec as of revision 2026-07-28, and the tool surface that follows from it |
| 06 | `06-demo-film.md` | how technical demo films are structured, and what we applied |
| 07 | `07-webgl-performance.md` | why the 3D scene ran at 6.7 fps, measured cause by cause |
| 08 | `08-failure-atlas.md` | **every remaining failure of the composed system, with the utterance and its probability** |
| 09 | `09-training-log.md` | four data rounds, what triggered each, and the leakage discipline |
| 10 | `10-intent-and-routing.md` | every intent checkpoint, the head-length nuance, why the better model did not ship |
| 11 | `11-calibration-and-risk.md` | temperature scaling, the conformal bound, and the uncomfortable number inside it |

## How the research was done

Three rules, applied in this order:

1. **Primary sources first** — specs, papers, vendor docs, price pages — with the revision or date
   recorded next to the claim, because two of the things we depended on changed recently (the MCP
   transport rules, and Groq's per-model pricing).
2. **Measure what we can measure ourselves.** A vendor's latency claim is a hint; a p50 from our own
   box is evidence. Everything in `report/` was measured here, on this hardware.
3. **When a measurement contradicts a document, the measurement wins and the document is corrected
   in place.** `01` contains exactly that: a section that argues a cause for the intent gap and then
   disproves it in the same page, rather than deleting the wrong turn.

That last rule is also why `PROVENANCE.md` keeps the harness bug and the rejected thresholds. A
research folder that only contains the conclusions is a marketing folder.

## Reading order

If you have ten minutes: `08-failure-atlas.md`, then `../docs/ARCHITECTURE.md`, then
`../PROVENANCE.md`. Those three are where the project is either convincing or not.

If you are checking a claim: `02-evaluation-methodology.md` explains what each number is measured on,
and `../REPRODUCE.md` has the command that regenerates it.
