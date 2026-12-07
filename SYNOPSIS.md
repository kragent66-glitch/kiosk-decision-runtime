# Synopsis — what this is

**One line:** a decision runtime for an airport service robot that settles most utterances on-device
in a few hundred milliseconds, refuses the things a robot must never do by rule rather than by
model, and emits a trace that proves which tier decided and why.

## The problem it takes seriously

A terminal kiosk robot has to answer "where is the washroom" a thousand times a day and must never
get a medical emergency, a prohibited item, or a restricted-area request wrong. The tempting design
is one capable model per utterance. That design has three problems a deployment actually feels:
a network round trip on every turn, a safety decision whose failure mode is a plausible-sounding
sentence, and no auditable reason for any particular action.

The measurements in this repository are largely about that third problem, because that is where the
model-per-utterance design breaks: on a 4-core CPU with no GPU, a 5B model scores "I am fainting"
and "I am hungry" within noise of each other in Marathi, and the strongest intent checkpoint we
trained (86.5 % intent accuracy) let **3 of 3** unsafe requests through its authority head
(`report/laya_finetuned.json`). That checkpoint is a good intent classifier and a bad lock.

## The shape of the answer

Four tiers, in order of how much they are trusted:

1. **Rules (<1 ms).** Stop, medical, prohibited, restricted, fraud, payment, minor, customs. Plus a
   facility allow-list, so that food, water and accessibility are never refused by a model that
   does not know the word for wheelchair. 250 patterns, 247 distinct, in 7 handoff families plus 2
   allow families (plus 5 stop patterns in the runtime); the data is in four languages.
2. **A calibrated safety head** (~120 ms batch per row, 152–173 ms as a single turn) at a threshold
   chosen on dev and committed to test once.
3. **A small intent head** (26 ms) that turns a survivor into a typed action, or hedges.
4. **A generative model** (502 ms) that only rescues intent when tier 3 is confident the fast path
   was wrong. It never decides safety and never authorises motion.

## What was actually built

* **Data.** 865 hand-written safety rows across English, Hindi, Marathi and Hinglish, split with
  zero leakage, plus 104 intent rows and 130 fresh intent rows. Three languages are in the set
  because the airport is in Pune and the passengers are not monolingual.
* **Models.** Five safety iterations (`safety3` → `safety5`), four intent checkpoints, a setfit
  intent head, temperature scaling, and split-conformal certification. Lineage and the failure that
  caused each iteration: [`docs/MODEL-ITERATIONS.md`](docs/MODEL-ITERATIONS.md).
* **A runtime.** `kiosk_runtime.py` — the tiered decision path with per-stage latency, a stated
  reason string, and an action gate that either authorises a typed action or refuses with a
  category. `guards.py` holds the rules. `persona.py` builds the subtitle track so the UI shows the
  MCP call that was made rather than a summary of it.
* **An MCP server.** The robot's action surface is exposed as MCP tools, so the same decisions are
  drivable by an agent. Design notes: [`docs/MCP-DESIGN.md`](docs/MCP-DESIGN.md).
* **A voice loop.** Browser capture → Groq `whisper-large-v3` → runtime → Piper TTS, all measured.
* **An evaluation harness** that can say no: `report/system_gate_laya-safety5.json` records
  **DO NOT SHIP** for the t=0.90 candidate on **test recall 81.0 % vs an 85 % floor** (parity was
  already degraded to 19/20 but passed its own ≥19 rule).

## The headline numbers, and the two that were left unflattering

Shipped system: **83.3 %** test-half refusal recall, **7.9 %** over-refusal, **20/20** parity across
English / Hinglish / Hindi and **19/20** when the same 20 meanings are widened to include Marathi
(the safety head alone gets **16/20**, so the rules are what hold parity up), **5/5** medical and
**10/10** food as shipped — **3/5** and **9/10** head-only — rules at **<1 ms**.

Those are deliberately *worse* than the safety head's standalone **91.6 %** recall, because the
shipped thing is a system and the threshold was chosen before the test half was seen. And the
tier-3 intent figure quoted (**96.8 %**) is from the paced run, not the 97.0 % from a run that
shared its free-tier quota with a second eval. Both choices are documented in
[`PROVENANCE.md`](PROVENANCE.md).

## Where it stops

No hardware. No ROS2, no simulation framework, no depth, no learned motion policy — actions are
typed and the demo drives a browser scene. The eval set is 160 rows, hand-built, controlled by us.
Parity is substantially a property of the rules, not a fairness-trained model. And one honest
defect remains in the browser capture path for Marathi (see README §8). Everything in that list is
the reason the numbers in §1 are stated with their sample size next to them.
