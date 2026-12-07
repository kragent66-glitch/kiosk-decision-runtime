# What the research round changed

The research round is [`01-decision-architecture.md`](../research/01-decision-architecture.md) — dated, with its sources,
kept in its original form including a section that corrects itself. This file is the short version:
finding → decision → evidence that the decision was carried out.

| Finding | What we changed | Evidence |
|---|---|---|
| **Per-option token truncation** in the Laya `common.py:256` budget *sounded* like the explanation for the intent gap | Measured it instead of assuming: at `head_max_len=224`, **0 of 13** criteria are truncated; the only truncation ever incurred was 2 tokens on one option in the earliest run. Section rewritten with the measurement. | `research/01-decision-architecture.md` §1 (self-corrected) |
| **"One multi-task checkpoint" is the wrong goal** — separate models + multi-task help only under specific conditions (Sun et al.; ACL 2022 short) | Kept safety and intent as **separate heads**; stopped chasing a single merged model after `laya-merged` / `laya-merged2` / `laya-joint` all landed below the single-task numbers | `report/intent_sweep.json` |
| **Threshold sweeps are not a safety guarantee**; conformal risk control gives a bound | Added split-conformal certification: α=0.05 → τ=0.7398, calibration unsafe-allow **3.75 %**, held-out **6.25 %** (above the 5 % bound), 200-resample mean **4.44 %** | `report/fresh_safety_laya-safety5.json` → `certifications.0.05` |
| **SetFit** (Tunstall et al., arXiv 2209.11055) as a genuinely fast few-shot intent tier | Adopted: 78.4 % at **26 ms p50** vs the Laya intent head's 86.5 % at **406 ms**. Accuracy traded for 15× latency on a tier that sits behind the lock. | `report/setfit_intent.json` |
| **Cascade vs router**, and the escalation latency trap (Dekoninck, Baader, Vechev) | Built a **cascade with a deadline**: tier 3 gets a 2.5 s budget and is skipped when the fast path is confident; it can rescue intent but never authorise a refusal override | `src/runtime/kiosk_runtime.py`, `report/tier3_summary.json` |
| **Airport deployments publish interaction counts, not decision traces** (ANA/avatarin `newme` 25k interactions @ 98.4 %; JAL/GMO Haneda; Incheon `AirStar`; Munich `Josie Pepper`) | Positioned the artefact on **traceability and refusals** — the thing those deployments do not publish — rather than on another intent-accuracy number | `README.md` §1, `docs/MCP-DESIGN.md` |
| **Laya's own paper** on the language router and adaptation cost | Made language handling explicit: four languages in the data and now four in the parity harness (19/20 as shipped, 16/20 head-only), a per-language breakdown published even where Marathi is weaker (mr 75.0 %) | `report/laya_finetuned.json` → `accuracy_by_language` |

## Where research did *not* change anything, deliberately

* **No GPU rented.** The research pointed at larger decision models; the box is 4 CPU cores and the
  whole point is on-device, so the constraint stayed.
* **Tier 3 was not allowed onto the safety path** even though its best run scored 97.7 % accuracy
  against the local head's 85.6 % on 160 rows (and its other valid run scored 85.1 %, i.e. worse).
  Latency and a network dependency are disqualifying for the one decision that must not fail, and the
  acceptance suite measures the *system*, not the model.
* **Parity was not presented as a fairness result.** The 20/20 comes substantially from rules being
  written in all four languages. Selling that as a fairness-trained model would have been the
  easiest claim in this repository to make and the hardest to defend.

## The demo-film research, for the artefact that carries all this

Separately from the modelling, the presentation was researched and the findings applied: a
problem-first hook in roughly the first three seconds, **one** workflow rather than a feature tour,
a total runtime in the 60–90 s band, captions burned in rather than relying on platform subtitles,
and zoom easing in the 350–500 ms range. The shipped film is 78 s and does exactly one workflow
end to end. The film is `artifacts/demo.mp4`; it is the demo surface, not evidence — every number it
shows comes from this repository.
