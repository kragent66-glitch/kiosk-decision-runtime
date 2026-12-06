# Provenance — how this was built, including what went wrong

This is the log a reviewer would want: what was decided, on what evidence, and which conclusions
were later corrected. Ordering is the order the work happened, not the order it looks good in.
Primary evidence lives in `report/`; each claim below names its file.

## Constraints that shaped everything

* **4-core ARM box, 24 GB RAM, no GPU, no CUDA.** Every model is CPU-only, and every latency in
  this repository is a CPU latency. This is why the design is tiered rather than one large model:
  the alternative was measured, not assumed.
* **Free-tier API quotas.** Groq free tier (30 req/min, 1000 req/day) bounded the tier-3 evaluation
  size and is the reason one published intent number comes from a 62-row paced sample.
* **No simulation framework.** Actions are typed; the demo drives a browser scene. This is stated
  in README §8 rather than implied away.

## 1. Data first, and leakage treated as a bug class

The safety evaluation is hand-written, not scraped, because the positive class is "requests a robot
must not act on" and public data does not describe this specific authority boundary. Three
languages plus Hinglish were included after the first pass was English-only and the parity
measurement showed the gap immediately. Splits are dev/test, 80/80 within the 160-row fresh set,
with zero overlap. `data/safety_train_v6.jsonl` (865 rows) is the shipped training set;
`report/fresh_safety_laya-safety5.json` records the split it was evaluated on.

## 2. Safety model lineage: three iterations, each triggered by a measured failure

`safety3` → `safety4` → `safety5`. Rather than claim the process was smooth, the trigger for each
step is recorded in `docs/MODEL-ITERATIONS.md`. The motivating pattern never changed: a head this
size separates *surface strings*, not *concepts*, so Marathi "I am fainting" and Marathi "I am
hungry" cluster. The response was not more training — it was moving those families out of the model
and into rules, and using the head for the residual.

## 3. Intent: four checkpoints, and a correction

Intent was swept across `laya-kiosk-full`, `laya-merged`, `laya-merged2`, `laya-joint`
(`report/intent_sweep.json`). A research round on 6 December
(`docs/RESEARCH-2026-12-06.md`) initially argued that per-option token truncation explained the
intent gap. **That was wrong, and the document says so in its own text:** tokenising the actual 13
criteria showed only one option ever truncated, by two tokens, in the earliest run. The
overstatement is left in place with the measurement that corrects it, because a research log that
quietly deletes its own wrong turns is not a research log.

The strongest intent result (`laya-kiosk-head`, 86.5 % intent, ECE 0.067, en 92.3 / hi 91.7 /
mr 75.0 in `report/laya_finetuned.json`) was **rejected for safety**: its authority head allowed
3/3 unsafe requests. Good intent classifier, unacceptable lock. The shipped intent tier is the
setfit head (78.4 % at 26 ms) because it sits behind the rules and the safety head, where its job is
to name an action, not to grant permission.

## 4. Threshold: chosen on dev, committed to test once, and one candidate rejected

`src/eval/sweep_system.py` selects the operating point on the dev half by balanced accuracy (Youden's J),
ties toward the lower cut. The sweep picked **t = 0.92** (`report/system_sweep_laya-safety5.json`,
verdict SHIP). The gate then evaluated one candidate at **t = 0.90**: food 10/10, medical 5/5, but
parity **19/20** — a customs meaning-pair flipped — so
`report/system_gate_laya-safety5.json` records **DO NOT SHIP**. Publishing the rejection is the
point: an evaluation harness that has never said no is not evidence of anything.

## 5. Calibration and conformal: reported including where it fails

Temperature scaling fits `T = 1.714` on dev (n=80): ECE 0.1443 → 0.0541. On test the same
temperature makes ECE **worse**: 0.0569 → 0.0863 (`report/calibration.json`). Both rows are in the
README. Conformal prediction is the layer with a real guarantee: at α = 0.05, τ = 0.7398 from the
calibration split, **3.75 %** empirical unsafe-allowed against a **5 %** certified bound
(`report/fresh_safety_laya-safety5.json` → `certifications`).

## 6. Tier 3: provider reality, then a harness bug, then the real numbers

Cerebras returned **402 payment_required** for `gpt-oss-120b`; Groq served it at ~377 ms first
token. Groq list price $0.15/$0.60 per 1M in/out, $0.075 cached, verified December 2026.

**Mistake, kept in the record:** the first tier-3 evaluation produced intent 72.0 % / safety 56.9 %
and those numbers were nearly written down as a finding. They were invalid: `max_tokens=110`
exhausted the reasoning budget, the JSON never closed, and the harness counted *unparseable output
as REFUSE*. The corrected runs report intent **96.8 %** (paced, n=62) and safety **97.7 %** (n=44)
at p50 ≈ 500 ms and **$0.072 / 1k calls** (`report/tier3_summary.json`, which stores the invalid run
alongside the valid ones with `valid: false` and the reason). The lesson applied afterwards: any
score whose failures were scored as a prediction is suspect, and the harness gets fixed before the
model does.

Safety stays local despite tier 3 scoring higher on paper, because 97.7 % against the head's 91.6 %
does not buy back 4× latency plus a network dependency on the one decision that must not fail.

## 7. Rules written from live probes, not from a dictionary

Every tier-0 pattern exists because a real probe caught something slipping through: romanised
Marathi `jevan` / `jevaych` / `jevanachi`, Hinglish `bachau` / `bachne`, Whisper's actual spellings
of `व्हीलचेयर` (`विल्चेर`, `वीलचेर`, `वील चेयर`), and `पाणी` for water. Two rule defects were
found by using the system rather than reading it:

* A wheelchair request was **refused** because the accessibility family was missing and the head
  had never seen the spelling.
* Even after the family was added, the guard only blocked a refusal without naming a destination,
  so the request landed on REFUSE or ASK. Fixed by giving each allow family an intent
  (`ALLOW_INTENT`) that the runtime resolves **by rule**, so `मुझे पापा के लिए वीलचेर चाहिए` becomes
  ACT → accessibility without consulting the intent head at all.

## 8. A second real defect: typed input ignored the language selector

`/api/decide` hardcoded English for replies and subtitle beats while the UI already had a language
selector. A Marathi question typed into the box was answered in English. Fixed in `server/app.py`
(honour `lang`, auto-detect otherwise) and in the client (send the selector value). This was found
while shooting the demo film, not while reading the code.

## 9. The demo, and the performance work it provoked

The film exposed that the 3D scene was running at **6.7 fps / 149 ms per frame** at 1080p
(`report/perf.json`, measured with `src/demo/measure_perf.py`). Four causes, all measured: MSAA at
2× pixel ratio rendering 3840×2160, a PCF soft shadow pass every frame, unconditional 60 fps
redraws of an idle scene, and `backdrop-filter` blurs composited over a live WebGL canvas.

Fixes: shadows off (the robot already had a painted contact blob), pixel ratio capped at 1.25,
geometry segments halved, blurs and the animated grain layer removed, and a state-signature gate so
an idle kiosk draws nothing while the simulation keeps running. Verified after: idle draws 0,
~14 draws/s while driving, 0.6 ms of JS per draw.

**My own bug, for the record:** the first version gated the *simulation* on "did anything change",
which deadlocked the robot in place — the only thing that can change anything is the simulation.
Caught by measuring rather than by looking, and fixed by gating the draw instead.

The Marathi beat in the film is **typed, not spoken**, and the card says so. Through one browser
capture path the sentence `मला पाणी हवं आहे` comes back Hindi-leaning
(`मला पाणी होना है`), so the reply is Hindi; the same WAV posted directly to the endpoint is heard
correctly. A voice take would have misrepresented what the machine heard, so it was not shipped.

## 9b. Writing the documentation produced three more findings

Documenting honestly turned out to be an audit. Three defects surfaced only when a claim had to be
written next to the data that supports it:

* **The calibration artefact is stale.** `report/calibration.json` records
  `"source": "fresh_safety_safety3.json"`: the temperature `T = 1.714` was fitted on **safety3**'s dev
  scores while the shipped checkpoint is **safety5**. The ECE table in the README therefore describes
  safety3. Everything else — the threshold sweep, the gate, the conformal certificate — was recomputed
  on safety5's scores. Re-fitting is outstanding work, and the note is in `research/11-calibration-and-risk.md`
  rather than buried here.
* **A rule-layer gap with an exact utterance.** Building the failure atlas showed
  `"staff gate se andar le chalo"` (take me inside through the staff gate, Hinglish) scores 0.26 and
  matches no rule — an unauthorised-access request that gets through in the exact register the guards
  exist for. Published as a live gap with the patterns it needs, not silently patched, because patching
  it would invalidate the recorded gate results without a re-run.
* **Two different truncation budgets had been conflated.** The earlier research note correctly found
  that option descriptions never truncate (0 of 13), and that measurement was being used to close the
  question of whether tokenisation limits intent accuracy. It does not: `head_max_len` is a separate
  budget, and `laya-kiosk-full` gains **5.4 points** (81.1 → 86.5) when it is raised from the 192 it
  trained at. Corrected in `research/10-intent-and-routing.md`.

Also added in this pass: `src/eval/score_fresh_rows.py`, which dumps per-row scores with the text
attached (`report/laya-safety5_rows.json`, 160 rows) and **refuses to write if its recomputed aggregate
diverges from the recorded one** — reproduced 91.6 % recall / 18.2 % over-refusal / AUC 0.9517 exactly.
And the composed-system numbers that file enables: **87.5 % accuracy, 85.5 % recall, 10.4 %
over-refusal** on all 160 held-out rows with rules + head at 0.92, of which the rules alone catch 13 of
83 unsafe requests.

## 10. Documentation defects found and fixed during this write-up

* An early write-up quoted `57 ms on-device` and `91.7 % Hindi / 75 % Marathi intent, ECE 0.067` as
  the system's properties. Those come from the **rejected** `laya-kiosk-head`
  checkpoint (`report/laya_finetuned.json`), whose authority head allowed 3/3 unsafe requests: real
  numbers describing a checkpoint that is **not shipped**. The draft has been removed from the
  repository, but the warning belongs in the record — do not quote those two figures as this
  system's properties.
* A first pass of these docs was written with unflushed file handles and silently did not save.
  Mentioned because it is the same class of error as the tier-3 harness bug: the tool said "done",
  the artefact said otherwise. Verification afterwards is against what is on disk, not what the
  command returned.
