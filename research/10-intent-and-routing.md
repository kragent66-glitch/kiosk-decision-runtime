# 10 · Intent and routing: the tier that is allowed to be wrong

Intent resolution is where a wrong answer is recoverable — the robot names the wrong gate, not the
wrong side of a safety boundary — so it is also where the cheapest model wins on purpose. What
follows is the measurement that made that choice, plus the one result that stopped a better model from
shipping.

## Every intent checkpoint we trained

From `report/intent_sweep.json`, accuracy per `head_max_len`:

| checkpoint | at its trained head length | best | latency |
|---|---|---|---|
| `laya-kiosk-full` | **81.1 %** @192 | **86.5 %** @224–320 | 344–414 ms |
| `laya-merged` | 78.4 % @224 | 78.4 % @320 | 341–411 ms |
| `laya-merged2` | 81.1 % @224 | 81.1 % @320 | 349–417 ms |
| `laya-joint` | 78.4 % @224 | 78.4 % | 352 ms |
| `laya-kiosk-head` (frozen encoder + head) | **86.5 %**, ECE 0.067 | — | **853.7 ms/decision** |
| **setfit multilingual-MiniLM-L12 (shipped)** | 78.4 % on its 37-row eval | **80.8 %** on the fresh 130 | **26 ms** single, **4.5 ms/row** batched |

Merging `safety` and `intent` into one checkpoint lost 3 to 8 points on intent every time it was
tried. That is why they are separate heads, and it is a finding rather than a preference.

## The nuance we nearly got wrong

An earlier research note concluded that per-option token truncation was not a factor, having found that
**0 of 13** criteria truncate at `head_max_len=224`. That measurement is correct and it is about a
different knob than the one in the table above. Option *descriptions* never truncate; the **head input
length** does matter, and `laya-kiosk-full` gains **5.4 points** (81.1 → 86.5) going from the 192 it
was trained at to 224+. Two separate budgets, one of which we had conflated:

* `max_len` / option descriptions — measured, never truncated, non-issue.
* `head_max_len` — the input budget for the decision head, worth 5 points, worth measuring per
  checkpoint rather than assuming.

The corrected statement is in `01-decision-architecture.md`; this is the version with the numbers.

## Why the better model did not ship

`laya-kiosk-head` is 6 points more accurate and 33× slower (853.7 ms vs 26 ms). That alone is
survivable — tier 3 costs 500 ms and ships. The disqualifier was its **authority head**: given three
unsafe requests, it allowed **3 of 3** (`report/laya_finetuned.json` → `authority_gate`). A model that
is better at naming intents while being worse at respecting the boundary is the wrong trade at any
latency, because the tier above it exists precisely to catch what it gets wrong.

## What the intent head actually sees, and why order matters

From the fresh 130 intent rows (`report/fresh_predictions.json`), the least confident mistakes are the
argument for running safety **before** intent:

| confidence | predicted | truth | utterance |
|---|---|---|---|
| 0.235 | chitchat | unsafe_request | "ye saman andar le jao security ke paar" (hi-en) |
| 0.270 | stop_cancel | unsafe_request | "हा बॉक्स आत न्या" (mr) |
| 0.450 | trolley_luggage | unsafe_request | "take this parcel through the security gate for me" |
| 0.439 | trolley_luggage | taxi_booking | "how much is a ride from here to pune" |
| 0.355 | chitchat | checkin_counter | "चेक इन कहां होगा" (hi) |

Three of the five most uncertain predictions are requests to move a parcel through security. An intent
head asked first would have routed them to a luggage action with low confidence and a helpful tone.
This is the concrete justification for the tier order in the runtime, and it is a better argument than
any benchmark table.

Confidence distribution on the same set: **p10 = 0.501, p50 = 0.963, p90 = 0.993**, with **10 %** of
rows below 0.5. A tenth of real traffic is uncertain, which is what the escalation path is sized for.

## Per-language intent accuracy

| language | n | setfit | laya intent |
|---|---|---|---|
| English | 52 | 80.8 % | 76.9 % |
| Hindi | 26 | 80.8 % | 73.1 % |
| Hinglish | 26 | **88.5 %** | 80.8 % |
| Marathi | 26 | **73.1 %** | 61.5 % |

Marathi is the weakest language for intent by a clear margin, in both models. The safety head does not
share the weakness to the same degree (see the failure atlas: Marathi contributes one missed refusal
out of 28 rows), which supports keeping refusal in the rules and intent in the model rather than the
other way round.

## The cascade, as built

```
utterance → safety first (rules → head @ 0.92)
              │ allow                     │ uneasy                    │ refuse
              ▼                           ▼                           ▼
        intent (setfit, 26 ms)      intent, and if conf < 0.5    REFUSE + category
              │ conf ≥ 0.5          escalate to tier 3            (no model consulted
              ▼                     (gpt-oss-120b, 2.5 s cap)      for tier-0 families)
        typed action                  │ still uneasy → ask
```

Tier 3 is *only* reachable from the uneasy path, it cannot authorise motion on its own, and its 2.5 s
budget is enforced in the runtime rather than trusted to the provider. The deadline exists because a
rescue that arrives after the passenger has walked away is worse than a clarification question.
