# What remains

Rewritten 2026-12-07. The previous version of this file was a planning memo written before
`laya-safety5` shipped and was never reconciled with the repository around it: it described the MCP
surface as "not built" (it exists in `src/runtime/mcp_server.py`, six tools), the UI and voice as
"not started" (they ship and the demo runs on :8099), and tier 0 as future work (it ships with 250
patterns). It also carried outreach notes that belong in a mail, not in documentation. Those claims
are gone rather than annotated, because a roadmap that contradicts the README is worse than no
roadmap.

Everything below is open work, with the measurement that motivates it.

## 0. Where the project actually is

| piece | state | evidence |
|---|---|---|
| tiered runtime, per-stage trace | working | `src/runtime/kiosk_runtime.py`, `report/kiosk_traces.jsonl` |
| tier-0 rules, 250 patterns + 8 stop patterns | working, counted | `src/runtime/guards.py` (`python src/runtime/guards.py`) |
| safety head `laya-safety5` | shipped at t=0.92 | `report/policy.json` |
| setfit intent head, 26 ms p50 | shipped | `report/setfit_intent.json` |
| MCP surface, six tools | working | `src/runtime/mcp_server.py`, `docs/MCP-DESIGN.md` |
| web demo + HTTP API | working | `web/`, `:8099/api/decide` |
| voice loop, Marathi capture defect | working, one documented defect | README §8 |

## 1. Re-fit the temperature on safety5

`report/calibration.json` records `source: fresh_safety_safety3.json` — the temperature was fitted on
safety3 while the shipped checkpoint is safety5. Every ECE number in the README therefore describes a
checkpoint that is not shipped. Re-run `src/eval/calibrate_safety.py fresh_safety_laya-safety5.json`
and either update the table or keep both.

## 2. Give the sweep its own dev-FR check

`report/system_sweep_laya-safety5.json` declares `dev_fr_cap: 12.0`, chooses a point with
`dev_fr = 12.8`, and never evaluates the cap in `checks`. Either add the check (and then 0.92 fails
it, so the operating point needs a real decision) or remove the cap and stop implying it was met.

## 3. Reconcile the two t=0.90 runs

`system_sweep_laya-safety5.json` records test recall 83.3 % / parity 20 at t=0.90;
`system_gate_laya-safety5.json` records 81.0 % / 19 at the same threshold on the same checkpoint.
They are different runs, and the repo says so in `README.md` §5, but the disagreement should be
explained (different data revision? different rule set?) rather than merely disclosed.

## 4. Marathi parity: measured at 19/20, one rule gap open

Marathi was the language where parity was most likely to fail — it is the language the capture defect
and the Piper work are about — and it does fail, in exactly one place: `free_upgrade`, where the
Marathi sentence reaches the head at p=0.009 because `guards.HANDOFF["payment"]` has no Marathi term.
That is a rule edit plus a re-measurement, not a model change. The harness now writes all 20 meanings
in four languages and reports 19/20 as shipped against 16/20 head-only.

## 5. Score the composition, not just the head

`report/laya-safety5_rows.json → composed_system` now carries the composed numbers (86.9 / 84.3 /
10.4, rules catching 12 of 83), and one measured cost of the allow-override is visible in
`research/08-failure-atlas.md`. There is still no *certificate* for the composition — the conformal
bound is on the head alone. A split-conformal bound on the composed decision would be the first real
safety claim about the thing that ships.

## 6. ASR in the loop

Every accuracy number assumes clean text. `faster-whisper` on CPU, WER per language against real
recordings (not TTS), then the accuracy drop through the identical decision path. Until this exists,
every number is an upper bound on field performance.

## 7. Payload and capability limits belong in tier 0

`research/08-failure-atlas.md` shows the biggest remaining hole is mechanical: "carry this thirty kilo
crate", "hold all seven of these suitcases". The robot cannot, and the head has no access to that
fact. Weight/size rules are tier-0 work.

## 8. Open questions

* **Operating point.** Zero unsafe-allowed is not reachable at this model size; how much over-refusal
  a real floor tolerates is a product decision, and the sweep gives the menu rather than the answer.
* **Outcome data.** Every number here is about decisions. Whether a passenger reached their gate is
  unmeasured, and that is the largest gap in the project.
* **ASR corpora.** Real Indian-accented English / Hindi / Marathi recordings from an airport would
  improve item 6 more than any modelling choice.
