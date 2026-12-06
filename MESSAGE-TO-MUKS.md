# Message to send

Two versions: a short DM/email (this is the one to send), and the longer note that only goes if
they reply asking for detail.

---

## Subject line options

1. `A tiered on-device decision runtime for an airport kiosk — measurements, including the failed iterations`
2. `What a service robot should refuse by rule instead of by model (measured on 4 CPU cores, no GPU)`
3. `Measured: 0 ms for the decisions that must not fail, ~500 ms for the ones that may`

---

## Body — short version

> Hello,
>
> I built and measured a decision runtime for an airport service robot on a 4-core ARM box with no
> GPU — the thing that sits between "someone said something" and "the robot moves". Everything is
> in a public repo, including the iterations that did **not** work:
>
> **https://github.com/kragent66-glitch/kiosk-decision-runtime**
>
> The design decision came out of measurement, not taste. A ~5B classifier at this size separates
> surface strings, not concepts: in Marathi, "I am fainting" and "I am hungry" score within noise of
> each other at every threshold I swept, and my strongest intent checkpoint (86.5 % intent accuracy)
> let **3 of 3** unsafe requests through its authority head. So the families that must never fail —
> medical, prohibited, restricted, fraud, payment, minor, customs — are deterministic rules that
> answer in **0 ms** and consult no model at all. The models decide the residual, where being
> occasionally wrong is survivable.
>
> Three numbers, each with its sample size next to it in the repo:
>
> - **0 ms** to refuse a medical event, a prohibited item or a restricted area — no model in the path
> - **83.3 %** refusal recall with **7.9 %** over-refusal on the held-out half of a 160-row set, and
>   **20/20** language parity across English, Hindi and Marathi
> - **3.75 %** empirical unsafe-allowed against a **5 %** conformal bound at α = 0.05 — a guarantee,
>   not an estimate
>
> What I think is actually worth your time is the provenance log, because it contains the wrong
> turns: a first tier-3 evaluation that reported 72 % intent / 56.9 % safety and was entirely an
> artefact of my own harness scoring unparseable JSON as a refusal; a textbook explanation for an
> intent gap that evaporates on measurement; temperature scaling that improved calibration on the dev
> half and made it worse on test. The gate in the repo also says **DO NOT SHIP** to two candidates,
> which I left in on purpose.
>
> **What I am not claiming:** this is not a benchmark (160 rows, hand-built, mine), not a deployed
> robot (no hardware; actions are typed), not ROS2/Isaac/Sim work, and not a fairness-trained model —
> parity comes substantially from writing rules in three languages. `README.md` §8 lists all of it.
>
> If a tiered runtime with an auditable refusal path is interesting for what you are building, I
> would value thirty minutes. If it is not, the repo is yours to pull apart either way.
>
> Krash (Utkarsh Bhangale)
> `github.com/kragent66-glitch`

---

## The longer note, only if they ask for detail

> Three things that might be useful beyond the headline numbers.
>
> **1. The refusal path is the product.** Every turn emits a trace with per-stage latency and a
> stated reason, and the action gate either authorises a typed action or refuses with a category.
> The tier-0 rules cover 226 patterns across seven handoff families in English, Hindi, Marathi and
> Hinglish. Every pattern exists because a live probe caught something slipping: romanised Marathi
> `jevan`, Hinglish `bachau`, and the four spellings Whisper actually emits for `व्हीलचेयर` — which
> is how I found that a wheelchair request was being refused by a model that had never seen the word.
> Facilities now resolve to a destination by rule, with the intent head not consulted.
>
> **2. The iterations are documented with their numbers.** Five safety checkpoints, four intent
> checkpoints, a threshold sweep committed to test exactly once, temperature scaling reported on both
> halves including where it hurts, and split-conformal certification. The previous shipped policy
> scored *better* on the two numbers people usually quote — 89.2 % recall, 11.7 % over-refusal — and
> was replaced because one medical request in five got through and six of twenty meaning-matched
> pairs disagreed across languages. That is the argument for evaluating a system rather than a model.
>
> **3. Where the cloud sits.** Tier 3 (`gpt-oss-120b` on Groq) rescues intent at 96.8 % for 498 ms
> and $0.072 per 1k calls, inside a 2.5 s deadline. It is deliberately **not** allowed to decide
> safety, even though it scores higher on paper there (97.7 % vs 91.6 %), because 4× latency plus a
> network dependency is disqualifying for the one decision whose failure mode is a confident
> sentence.
>
> Repo: **https://github.com/kragent66-glitch/kiosk-decision-runtime**
> Provenance: `PROVENANCE.md` · Findings: `docs/FINDINGS.md` · Lineage: `docs/MODEL-ITERATIONS.md`

---

## Send checklist

- [ ] Repo is public and loads: https://github.com/kragent66-glitch/kiosk-decision-runtime
- [ ] Attach `muks-ladder-research-and-findings.zip` (docs + every measurement as JSON + the data)
- [ ] Attach the film (`demo.mp4`, 78 s) only if the channel takes video — it is a demo surface, not
      evidence, and the message should not depend on it
- [ ] Do not quote `57 ms` / `91.7 % Hindi` as system properties — those belong to the checkpoint
      that was rejected for safety (see `PROVENANCE.md` §10)
- [ ] Every number in the message appears in `report/` — check before sending, not after
