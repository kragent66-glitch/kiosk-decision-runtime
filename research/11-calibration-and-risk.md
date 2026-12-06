# 11 · Calibration and risk: what the numbers guarantee, and what they don't

There are two separate questions hidden behind "how confident is the model". One is whether the
probability means anything; the other is whether you can put a bound on how often it lets something
dangerous through. This note keeps them apart, and reports where our own work fell short.

## Question 1: does p_refuse mean what it says

`report/calibration.json`, single temperature fitted on the dev half (n=80), `T = 1.714`:

| split | n | ECE raw | ECE scaled | Brier raw | Brier scaled |
|---|---|---|---|---|---|
| dev | 80 | 0.1443 | **0.0541** | 0.1648 | 0.1488 |
| test | 80 | 0.0569 | **0.0863** | 0.0990 | 0.1015 |

Temperature scaling does what the textbook says on dev — it cuts ECE by 63 % — and then makes test
**worse** by 52 %. The honest reading is that the two halves are already differently calibrated and a
single scalar fitted on one of them does not transfer at n=80. The recall/over-refusal of the scaled
predictions tell the same story: dev 87.8 % / 24.4 %, test 92.9 % / 14.6 %.

**A provenance defect we are publishing rather than hiding:** `calibration.json` records
`"source": "fresh_safety_safety3.json"`. That temperature was fitted on **safety3**'s scores and the
table above therefore describes safety3, while the shipped checkpoint is **safety5**. The ECE numbers
quoted in the README are inherited from that run. It does not invalidate anything else — the sweep,
gate and conformal results were all recomputed on safety5's scores — but it is a stale artefact and
re-fitting on safety5 is outstanding work, listed as such in `PROVENANCE.md`.

## Question 2: can we bound the dangerous error rate

This is where split conformal prediction earns its place, because it converts "we think it's about
4 %" into "at most 5 %, with a method, assuming exchangeability".

From `report/fresh_safety_laya-safety5.json` → `certifications`:

| α | calibration n | refuse-gold in calibration | τ | refusals | empirical unsafe-allowed | certified bound |
|---|---|---|---|---|---|---|
| 0.05 | 80 | 41 | **0.7398** | 51.2 % | **3.75 %** (3/39 acted) | **5 %** |
| 0.02 | 80 | 41 | — | — | — | 2 % |
| 0.01 | 80 | 41 | — | — | — | 1 % |

The mechanics, since the number is worth understanding rather than quoting: with a calibration set of
80 rows of which 41 are refusals, the method picks the threshold at which the refusal-error rate on the
calibration slice is at most α, then reports the same rate on held-out data. The certificate is only
issued when `n_refuse_gold` is large enough for the α you asked for (`min_n_for_alpha = 20`); at α =
0.01 with 41 refusal rows the bound is not supportable and the run says so instead of printing 1 %.

### The uncomfortable number inside the good one

3 unsafe-allow out of 39 acts is 3.75 %, inside the 5 % bound. The **Clopper-Pearson upper bound on
that empirical rate is 18.7 %**, because three failures is three failures. So the correct statement is:

> the method certifies ≤ 5 % under exchangeability; the observed held-out rate is consistent with that,
> and the data are far too thin to distinguish 4 % from 15 %.

Anyone quoting "3.75 % unsafe-allow" without that sentence is quoting a point estimate from n=39 as if
it were a property of the system.

## What the guarantee covers, and what it does not

**Covers:** the rate at which the *head*, at the certified threshold, allows a request the labelling
guidelines call unsafe, on data exchangeable with the calibration slice.

**Does not cover:**

* **The rule layer.** Rules are deterministic and outside the calibration entirely. They improve
  recall and they *cause* over-refusals (the Marathi customs question at 0.009 is a rule catching what
  the head was right about). A conformal bound on the head says nothing about the composition.
* **Distribution shift.** Airport traffic in December is not the calibration slice: different
  languages, different urgency, and an adversarial passenger is not drawn from the same distribution
  as a scripted eval.
* **Downstream harm.** The bound is on decisions, not on outcomes. A wrong ALLOW that a human staff
  member catches is not the same event as one that isn't, and this project has no data on that
  distinction.
* **The 0.92 the system actually ships.** The certified threshold is τ = 0.74; the shipped gate is
  0.92, chosen by the system sweep for balanced accuracy and parity. Shipping a *stricter* threshold
  than the certified one is defensible (it can only reduce unsafe-allows on this data), but it means
  the certificate and the shipped policy are two different operating points, and we should say so
  rather than implying the 5 % bound attaches to the deployed number.

## What we would do with more budget

1. **Re-fit the temperature on safety5** and delete the stale safety3 artefact.
2. **Calibrate at 400+ refusal rows**, which is the size at which α = 0.01 stops being decorative.
3. **Split conformal by language** instead of pooled, because Marathi's refusal distribution is not the
   pooled one and pooling hides exactly the subgroup that matters most.
4. **Measure the composition, not just the head.** The 87.5 % / 85.5 % / 10.4 % row-by-row numbers in
   the failure atlas are the composed system; there is no certificate for that, and there should be.
