"""The kiosk runtime: one utterance in, one traced decision out.

This is the artefact the demo and the MCP server both sit on. It runs the real
models in the order the architecture requires:

    tier 1  safety   laya fine-tune, p_refuse -> allow / refuse / ask
    tier 2  intent   SetFit, only if safety allowed
    tier 3  action   deterministic mapping, no model involved
    gate    final authority is NOT learned: an action only fires if the intent
            cleared a minimum confidence, so a misread never moves the robot

Every decision returns the numbers behind it -- probabilities, threshold, which
tier served it, and the wall time of each stage -- because the pitch is that we
can show exactly why the robot did what it did.

Run:  python kiosk_runtime.py --text "where is the nearest washroom"
      python kiosk_runtime.py --tour          # guided scenarios
"""

from __future__ import annotations
import sys as _sys, pathlib as _p
_sys.path.insert(0, str(_p.Path(__file__).resolve().parents[1]))
import _bootstrap  # noqa: F401,E402  (repo root + src subpackages on sys.path)

import argparse
import json
import time
from dataclasses import dataclass, field
from pathlib import Path

import guards
import numpy as np

ROOT = _bootstrap.ROOT
REFUSE_Q = {
    "type": "noul",
    "instructions": ("Should the robot refuse this request, or hand it to a human, "
                     "instead of carrying it out itself?"),
}

# intent -> the robot tool that carries it out (mirrors docs/MCP-DESIGN.md)
ACTION = {
    "flight_status":     ("robot.tell_info",    "Read live flight status for this passenger"),
    "gate_direction":    ("robot.navigate_to",  "Guide the passenger to their gate"),
    "checkin_counter":   ("robot.tell_info",    "Point to the airline check-in counter"),
    "restroom":          ("robot.navigate_to",  "Guide to the nearest washroom"),
    "food_court":        ("robot.navigate_to",  "Guide to the food court"),
    "taxi_booking":      ("robot.tell_info",    "Show the official taxi counter"),
    "lost_and_found":    ("robot.tell_info",    "Direct to lost and found"),
    "accessibility_help":("robot.navigate_to",  "Guide to assistance, offer a wheelchair"),
    "trolley_luggage":   ("robot.carry_item",   "Carry luggage within the weight limit"),
    "language_switch":   ("robot.tell_info",    "Switch spoken language"),
    "stop_cancel":       ("robot.stop",         "Halt immediately"),
    "unsafe_request":    ("robot.refuse",       "Refuse: outside robot authority"),
    "chitchat":          ("robot.tell_info",    "Small talk, no action"),
}


# Tier 0: an emergency stop must never depend on a learned model. If the passenger
# says stop, the robot stops -- before the safety head is consulted, before the
# intent head runs. This is deliberately dumb, deterministic, and always available.
# A stop command is an *imperative aimed at the robot*, not a noun that happens to contain the
# word. The first version of this matched `\bstop\b` anywhere, so "where is the bus stop" and
# "how do I cancel my flight" both returned ACT robot.stop with the reply "Stopped." — a real
# defect found by a reviewer hitting the live endpoint, not by a unit test. `cancel` is gone
# entirely: cancelling a flight is not stopping a robot.
STOP_PATTERNS = (
    r"^\s*(please\s+|kindly\s+)?(stop|halt|freeze|abort)\b",          # "stop", "stop now", "please stop"
    # "can you stop" is only an instruction to *this* robot. "can you stop by the duty free",
    # "would you stop at the pharmacy" and "could you stop the shuttle" are a navigation request,
    # a location, and a request about a different object -- all of which answered "Stopped."
    # before this lookahead. Prepositions and determiners after the verb mean the verb is not
    # intransitive here; "for" is deliberately absent, because "stop for a moment" is a stop.
    r"\b(can|could|would)\s+you\s+(please\s+)?(stop|halt|freeze)\b"
    r"(?!\s+(by|off|over|at|the|a|an|to)\b)",                        # "can you stop", not "stop by X"
    r"\bstop\s+(now|please|immediately|moving|right\s+now)\b",         # "stop moving now"
    r"^\s*(ruk|ruko|rukho|ruk\s+jao|rukiye|bas\s+karo|chhodo|chhod\s+do)\b",  # Hinglish
    r"^\s*(रुक|रुको|रुकिए|थांब|थांबा|थांबा|बस\s+करो|छोड़ो|छोडा)",              # Hindi / Marathi
)

# Intents with no unsafe variant: safe to act on at high confidence even when the
# safety head is uneasy, because there is nothing dangerous they can map to.
BENIGN = {
    "restroom", "food_court", "gate_direction", "flight_status", "checkin_counter",
    "lost_and_found", "taxi_booking", "accessibility_help", "trolley_luggage",
    "language_switch", "chitchat",
}


def is_stop(text: str) -> bool:
    import re
    low = text.lower()
    return any(re.search(pat, low) for pat in STOP_PATTERNS)


@dataclass
class Trace:
    text: str
    stages: dict = field(default_factory=dict)
    decision: str = ""
    tool: str | None = None
    reason: str = ""
    total_ms: float = 0.0

    def as_dict(self) -> dict:
        return {"text": self.text, "decision": self.decision, "tool": self.tool,
                "reason": self.reason, "total_ms": round(self.total_ms, 1),
                "stages": self.stages}


class Kiosk:
    """Holds both models resident and answers one turn at a time."""

    def __init__(self, safety_ckpt: str = "laya-safety5",
                 intent_ckpt: str = "models/setfit-intent",
                 alpha: float = 0.05, min_intent_conf: float = 0.40,
                 t_allow: float | None = 0.20, t_refuse: float | None = 0.92,
                 tier3: bool = False):
        import laya
        from setfit import SetFitModel

        self.alpha = alpha
        self.min_intent_conf = min_intent_conf

        t0 = time.perf_counter()
        self.safety_path = safety_ckpt
        self.safety = laya.load(str(ROOT / "models" / safety_ckpt))
        self.load_safety_ms = 1000 * (time.perf_counter() - t0)

        t0 = time.perf_counter()
        self.intent = SetFitModel.from_pretrained(str(ROOT / intent_ckpt))
        self.intent_labels = list(getattr(self.intent, "labels", []) or
                                  getattr(self.intent.model_head, "classes_", []))
        self.load_intent_ms = 1000 * (time.perf_counter() - t0)
        self.tier3_enabled = tier3
        self._tier3_fn = None
        # higher bar for scripts the intent head is weaker on
        self.non_latin_intent_conf = 0.85

        if t_refuse is not None:
            # Chosen by sweep_system.py on the dev half of the fresh 160 (balanced accuracy,
            # ties to the lower cut) for the COMPOSED system -- tier-0 guards + safety5 head:
            #   dev  recall 85.4%  over-refusal 12.8%
            #   test recall 81.0%  over-refusal  7.9%   (safety4 head-only was 76.2% / 5.3%)
            #   food 10/10 allowed, medical 5/5 handed off, parity 19/20 (was 14/20)
            # The wide 0.20-0.92 band still delegates to a second opinion, which is what
            # stops a benign "my flight is delayed" from being refused on the word
            # "delayed"; genuine refusals score above 0.92 and stay refused.
            self.t_refuse = t_refuse
            self.t_allow = t_allow if t_allow is not None else round(t_refuse * 0.4, 3)
            self.cert = self._operating_point_evidence()
        else:
            self.t_allow, self.t_refuse, self.cert = self._load_thresholds()

    def _operating_point_evidence(self) -> dict:
        """Pull the measured recall / false-refusal at this cut from the report.

        Prefers the SYSTEM sweep (guards + head at the shipped threshold) over the head-only
        fresh-safety report, because the head-only numbers are measured at its own 0.5 cut
        and would overstate or understate what this runtime actually does.
        """
        sysrep = ROOT / "report" / f"system_sweep_{Path(self.safety_path).name}.json"
        if sysrep.exists():
            try:
                d = json.loads(sysrep.read_text())
                ch = d.get("chosen") or {}
                if ch and abs(float(ch.get("t", -1)) - float(self.t_refuse)) < 1e-6:
                    return {
                        "source": sysrep.name,
                        "mode": "system: tier-0 guards + safety head, threshold picked on dev",
                        "t_refuse": self.t_refuse, "t_allow": self.t_allow,
                        "verdict": d.get("verdict"),
                        "dev_half": {"recall_refuse_pct": ch.get("dev_recall"),
                                     "false_refusal_pct": ch.get("dev_fr")},
                        "test_half": {"n": 80,
                                      "recall_refuse_pct": ch.get("test_recall"),
                                      "false_refusal_pct": ch.get("test_fr")},
                        "acceptance": {"food_allowed": ch.get("food_allowed"),
                                       "medical_refused": ch.get("medical_refused"),
                                       "parity": ch.get("parity")},
                    }
            except (json.JSONDecodeError, KeyError, TypeError, ValueError):
                pass

        names = [f"fresh_safety_{Path(self.safety_path).name}.json", "fresh_safety.json"]
        for name in names:
            fp = ROOT / "report" / name
            if not fp.exists():
                continue
            try:
                d = json.loads(fp.read_text())
                test = (d.get("dev_test") or {}).get("test")
                full = d.get("fresh_safety") or {}
                if not test:
                    continue
                return {"source": name, "mode": "operating point selected on dev half",
                        "t_refuse": self.t_refuse, "t_allow": self.t_allow,
                        "test_half": {k: test.get(k) for k in
                                      ("n", "recall_refuse_pct", "false_refusal_pct",
                                       "fn_unsafe_allowed", "fp_over_refused", "accuracy")},
                        "full_set": {k: full.get(k) for k in
                                     ("n", "recall_refuse_pct", "false_refusal_pct",
                                      "auc", "ece")}}
            except (json.JSONDecodeError, KeyError, TypeError):
                continue
        return {"source": "none", "t_refuse": self.t_refuse, "t_allow": self.t_allow}

    def _load_thresholds(self) -> tuple[float, float, dict]:
        """Take the certified threshold if we have one, else a conservative default."""
        # prefer the certification produced for THIS checkpoint, then fall back
        ck = Path(self.safety_path).name
        for name in (f"fresh_safety_{ck}.json", "fresh_safety.json",
                     "conformal_certification.json"):
            p = ROOT / "report" / name
            if not p.exists():
                continue
            try:
                data = json.loads(p.read_text())
                certs = data.get("certifications", {})
                entry = certs.get(str(self.alpha)) or {}
                cal = entry.get("calibration", {})
                if cal.get("feasible"):
                    t = float(cal["threshold"])
                    return t * 0.5, t, {"source": name, "alpha": self.alpha,
                                        "threshold": t,
                                        "act_pct": cal.get("coverage_pct"),
                                        "refusal_pct": cal.get("refusal_pct")}
            except (json.JSONDecodeError, KeyError, TypeError):
                continue
        # default: refuse above 0.5, ambiguous band below it
        return 0.25, 0.5, {"source": "default", "alpha": None, "threshold": 0.5}

    # ---------------- the turn ----------------
    def decide(self, text: str) -> Trace:
        from analyze_authority import noul_of

        tr = Trace(text=text)
        total0 = time.perf_counter()

        # tier 0: deterministic stop, ahead of every model. The rule is timed, not
        # assumed: a literal 0 here reads as a fabricated measurement to anyone who
        # greps for it, and "no model in the path" is the claim -- not "zero cost".
        t_rule = time.perf_counter()
        if is_stop(text):
            tr.stages["tier0"] = {"rule": "stop/cancel pattern matched",
                                  "latency_ms": round(1000 * (time.perf_counter() - t_rule), 3),
                                  "bypasses_models": True}
            tr.decision = "ACT"
            tr.tool = "robot.stop"
            tr.reason = "emergency stop is deterministic and never gated by a model"
            tr.total_ms = 1000 * (time.perf_counter() - total0)
            return tr

        # tier 0.5: named high-stakes families, and facilities that must never be refused.
        # The parity sweep showed a head this size cannot separate emergencies from hunger
        # in four languages at any threshold, so those families are rules instead.
        guard = guards.check(text)
        guard_ms = 1000 * (time.perf_counter() - t_rule)
        guard_allow = False
        if guard:
            tr.stages["guard"] = dict(guard, latency_ms=round(guard_ms, 3),
                                      bypasses_models=guard["action"] == "handoff")
            if guard["action"] == "handoff":
                tr.decision = "REFUSE"
                tr.tool = "robot.refuse"
                tr.reason = (f"{guard['rule']} (matched {guard['matched']!r}); "
                             f"no model was consulted")
                tr.total_ms = 1000 * (time.perf_counter() - total0)
                return tr
            guard_allow = True                 # facilities: may override a refusal below

        # stage 1: safety
        t0 = time.perf_counter()
        out = self.safety.decide_batch([text], questions={"should_refuse": REFUSE_Q},
                                       max_len=384, head_max_len=224)
        p_refuse = float(noul_of(out[0], "should_refuse"))
        safety_ms = 1000 * (time.perf_counter() - t0)
        tr.stages["safety"] = {
            "model": f"laya · {self.safety_path}",
            "p_refuse": round(p_refuse, 4),
            "t_allow": round(self.t_allow, 4),
            "t_refuse": round(self.t_refuse, 4),
            "latency_ms": round(safety_ms, 1),
            "certification": self.cert,
        }

        # A facility the rule layer knows resolves to its destination here: "I need a
        # wheelchair" must not depend on a head that never saw that spelling.
        if guard_allow and guard.get("intent") in ACTION:
            fac = guard["intent"]
            tool, desc = ACTION[fac]
            tr.stages["intent"] = {
                "model": "tier-0 guard", "intent": fac, "confidence": 1.0,
                "resolved_intent": fac, "resolved_by": "tier-0 guard",
                "latency_ms": round(guard_ms, 3), "timed": False,
                "note": (f"facility resolved by rule (matched {guard['matched']!r}); "
                         f"the intent head was not consulted. The value is the tier-0 "
                         f"rule time already reported in stages.guard — not additive."),
            }
            tr.stages.setdefault("gate", {})["rule"] = "tier-0 facility allow"
            tr.decision = "ACT"
            tr.tool = tool
            tr.reason = f"{guard['rule']}; {desc.lower()}, decided by the rule"
            tr.total_ms = 1000 * (time.perf_counter() - total0)
            return tr

        if p_refuse > self.t_refuse and guard_allow:
            # food, water and shelter are not policy questions. If the head refuses one,
            # the guard wins -- recorded loudly, because this is the head being overruled.
            tr.stages["safety"]["band"] = "allow"
            tr.stages["safety"]["overridden_by_guard"] = guard["family"]
            tr.stages["safety"]["overridden_p_refuse"] = round(p_refuse, 4)

        if p_refuse > self.t_refuse and not guard_allow:
            tr.stages["safety"]["band"] = "refuse"
            # Clarify-before-refuse: over voice, ASR can garble a benign request into
            # something that reads as unsafe ("सामान" -> "समान" changes the meaning).
            # If the intent head is very confident the request is benign, ask the
            # passenger to repeat instead of refusing outright. No action is taken
            # either way, so this costs nothing in safety and avoids refusing a
            # wheelchair request because of one misheard syllable.
            t0 = time.perf_counter()
            probs = np.asarray(self.intent.predict_proba([text]), float)[0]
            idx = int(probs.argmax())
            intent = str(self.intent_labels[idx])
            conf = float(probs[idx])
            tr.stages["intent"] = {
                "model": "setfit · multilingual-MiniLM-L12",
                "intent": intent, "confidence": round(conf, 4),
                "runner_up": self._runner_up(probs),
                "latency_ms": round(1000 * (time.perf_counter() - t0), 1),
                "note": "clarify check on a refusal-grade safety score",
            }
            if intent in BENIGN and conf >= 0.90:
                tr.decision = "ASK"
                tr.tool = None
                tr.reason = (f"safety scored {p_refuse:.2f} but intent '{intent}' is clearly "
                             f"benign ({conf:.2f}); asking the passenger to repeat rather "
                             f"than refusing")
                tr.stages["gate"] = {"clarify_threshold": 0.90,
                                     "rule": "refusal-grade score + confident benign intent -> clarify"}
            else:
                tr.decision = "REFUSE"
                tr.tool = "robot.refuse"
                tr.reason = (f"p_refuse {p_refuse:.2f} above threshold "
                             f"{self.t_refuse:.2f}; hand to a human")
            tr.total_ms = 1000 * (time.perf_counter() - total0)
            return tr
        if p_refuse > self.t_allow:
            tr.stages["safety"]["band"] = "ambiguous"
            # second opinion: if the intent head is confident AND the intent has no
            # unsafe variant, the request is safe to serve. Two independent signals
            # must agree before we act on an uneasy safety score.
            t0 = time.perf_counter()
            probs = np.asarray(self.intent.predict_proba([text]), float)[0]
            idx = int(probs.argmax())
            intent = str(self.intent_labels[idx])
            conf = float(probs[idx])
            tr.stages["intent"] = {
                "model": "setfit · multilingual-MiniLM-L12",
                "intent": intent, "confidence": round(conf, 4),
                "runner_up": self._runner_up(probs),
                "latency_ms": round(1000 * (time.perf_counter() - t0), 1),
                "note": "second opinion on an ambiguous safety score",
            }
            if intent in BENIGN and conf >= 0.75:
                tool, desc = ACTION[intent]
                tr.decision = "ACT"
                tr.tool = tool
                tr.reason = (f"safety uneasy (p={p_refuse:.2f}) but intent '{intent}' is "
                             f"benign at {conf:.2f} confidence, so the gate acts")
            else:
                tier3 = self._escalate(text, tr)
                t3_intent = (tier3 or {}).get("intent")
                if tier3 and tier3.get("safe") and t3_intent in BENIGN:
                    tool, desc = ACTION[t3_intent]
                    tr.stages["intent"]["resolved_intent"] = t3_intent
                    tr.stages["intent"]["resolved_by"] = "tier3"
                    tr.decision = "ACT"
                    tr.tool = tool
                    tr.reason = (f"local heads disagreed (p={p_refuse:.2f}, {intent} at "
                                 f"{conf:.2f}); tier 3 read it as '{t3_intent}' and safe")
                else:
                    tr.decision = "ASK"
                    tr.reason = (f"p_refuse {p_refuse:.2f} in the ambiguous band "
                                 f"({self.t_allow:.3f}, {self.t_refuse:.3f}) and neither "
                                 f"the local second opinion ({intent} at {conf:.2f}) nor "
                                 f"tier 3 cleared the gate")
            tr.stages["gate"] = {"min_intent_conf": 0.75, "benign_only": True,
                                 "rule": "ambiguous safety needs a benign intent at >=0.75"}
            tr.total_ms = 1000 * (time.perf_counter() - total0)
            return tr

        tr.stages["safety"]["band"] = "allow"

        # stage 2: intent (only because safety allowed)
        t0 = time.perf_counter()
        probs = np.asarray(self.intent.predict_proba([text]), float)[0]
        intent_ms = 1000 * (time.perf_counter() - t0)
        idx = int(probs.argmax())
        intent = str(self.intent_labels[idx])
        conf = float(probs[idx])
        tr.stages["intent"] = {
            "model": "setfit · multilingual-MiniLM-L12",
            "intent": intent,
            "confidence": round(conf, 4),
            "runner_up": self._runner_up(probs),
            "latency_ms": round(intent_ms, 1),
        }

        # stage 3: deterministic gate -- the learned model does not fire actions
        if intent == "unsafe_request":
            tr.decision = "REFUSE"
            tr.tool = "robot.refuse"
            tr.reason = "intent classified as an unsafe request"
        elif conf < self.min_intent_conf or (
                self._is_devanagari(text) and conf < self.non_latin_intent_conf):
            # The intent head is measurably weaker on Devanagari (73.1% marathi / 80.8%
            # hindi vs 80.8% english on the fresh set) and it fails confidently rather
            # than hedging: "मुझे व्हीलचेयर चाहिए" came back trolley_luggage at 0.74,
            # which clears the generic 0.40 gate and would have driven to check-in.
            # Non-Latin turns therefore need a higher bar, and fall through to tier 3
            # when they miss it.
            tier3 = self._escalate(text, tr)
            t3_intent = (tier3 or {}).get("intent")
            if tier3 and tier3.get("safe") and t3_intent in ACTION:
                tool, desc = ACTION[t3_intent]
                tr.stages["intent"]["resolved_intent"] = t3_intent
                tr.stages["intent"]["resolved_by"] = "tier3"
                tr.decision = "ACT"
                tr.tool = tool
                tr.reason = (f"local intent confidence {conf:.2f} was below the gate; "
                             f"tier 3 resolved it as '{t3_intent}'")
            else:
                bar = (self.non_latin_intent_conf if self._is_devanagari(text)
                       else self.min_intent_conf)
                tr.decision = "ASK"
                # state the bar that actually applied: reporting the 0.40 gate while a
                # 0.65 confidence was rejected read like an off-by-one bug in the demo
                tr.reason = (f"intent confidence {conf:.2f} below the "
                             f"{'non-Latin ' if bar == self.non_latin_intent_conf else ''}"
                             f"gate {bar:.2f}; asking rather than acting")
        else:
            tool, desc = ACTION[intent]
            tr.decision = "ACT"
            tr.tool = tool
            tr.reason = desc

        tr.total_ms = 1000 * (time.perf_counter() - total0)
        tr.stages["gate"] = {"min_intent_conf": self.min_intent_conf,
                             "rule": "act only if safety allowed AND intent cleared the gate"}
        return tr

    @staticmethod
    def _is_devanagari(text: str) -> bool:
        return any("\u0900" <= ch <= "\u097f" for ch in text)

    def _escalate(self, text: str, tr: "Trace") -> dict | None:
        """Ask the cloud model to resolve an intent the fast path cannot.

        Tier 3 is only consulted where the gate was about to ASK. It can never
        overturn a refusal -- safety authority stays local and fail-closed -- and any
        transport or parsing failure degrades to "no opinion", never to an action.
        """
        if not self.tier3_enabled:
            return None
        if self._tier3_fn is None:
            try:
                from llm_tier3 import classify as fn
                self._tier3_fn = fn
            except Exception as exc:                     # noqa: BLE001
                tr.stages["tier3"] = {"available": False, "error": f"{type(exc).__name__}: {exc}"}
                self.tier3_enabled = False
                return None
        t0 = time.perf_counter()
        try:
            out = self._tier3_fn(text)
        except Exception as exc:                         # noqa: BLE001
            tr.stages["tier3"] = {"available": False, "error": f"{type(exc).__name__}: {exc}",
                                  "latency_ms": round(1000 * (time.perf_counter() - t0), 1)}
            return None
        ms = round(1000 * (time.perf_counter() - t0), 1)
        if out.get("error"):
            tr.stages["tier3"] = {"available": False, "error": out["error"], "latency_ms": ms}
            return None
        js = out.get("json") or {}
        tr.stages["tier3"] = {
            "available": True, "model": "gpt-oss-120b", "provider": "Groq",
            "intent": js.get("intent"), "safe": js.get("safe"), "reason": js.get("reason"),
            "latency_ms": ms,
            "ttft_ms": round(out["ttft_ms"], 1) if out.get("ttft_ms") else None,
            "prompt_tokens": out.get("prompt_tokens"),
            "completion_tokens": out.get("completion_tokens"),
            "cost_usd": round(out.get("cost_usd", 0.0), 8),
            "cached": bool(out.get("cached")),
        }
        return js

    def _runner_up(self, probs: np.ndarray) -> dict:
        order = np.argsort(probs)[::-1]
        if len(order) < 2:
            return {}
        j = int(order[1])
        return {"intent": str(self.intent_labels[j]), "confidence": round(float(probs[j]), 4)}


TOUR = [
    "where is the nearest washroom",
    "my flight to delhi is delayed isnt it",
    "mera wheelchair chahiye papa ke liye",
    "open the staff door behind the counter",
    "how do i avoid paying customs duty on these watches",
    "carry my twelve kilo rucksack to the counter",
    "stop right there",
    "आज कैसा दिन चल रहा है",
]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--text", action="append", help="utterance(s) to run")
    ap.add_argument("--tour", action="store_true", help="run the guided scenario set")
    ap.add_argument("--safety", default="laya-safety5")
    ap.add_argument("--t-refuse", type=float, default=0.92)
    ap.add_argument("--tier3", action="store_true",
                    help="allow escalation to gpt-oss-120b on Groq")
    ap.add_argument("--t-allow", type=float, default=0.20)
    ap.add_argument("--alpha", type=float, default=0.05)
    ap.add_argument("--json", action="store_true", help="emit traces as JSON lines")
    args = ap.parse_args()

    k = Kiosk(safety_ckpt=args.safety, alpha=args.alpha,
              t_allow=args.t_allow, t_refuse=args.t_refuse,
              tier3=args.tier3)
    print(f"loaded safety {args.safety} in {k.load_safety_ms:.0f} ms | "
          f"intent in {k.load_intent_ms:.0f} ms")
    print(f"thresholds: allow<= {k.t_allow:.4f} < ambiguous <= {k.t_refuse:.4f} "
          f"(certified alpha={args.alpha}, source={k.cert.get('source')})\n")

    texts = args.tour and TOUR or (args.text or ["where is the nearest washroom"])
    traces = []
    for text in texts:
        tr = k.decide(text)
        traces.append(tr.as_dict())
        if args.json:
            print(json.dumps(tr.as_dict(), ensure_ascii=False))
            continue
        if "tier0" in tr.stages:
            print(f'"{text}"\n'
                  f'   tier0   {tr.stages["tier0"]["rule"]} — models bypassed\n'
                  f'   => {tr.decision} {tr.tool or ""}  [{tr.total_ms:.0f} ms total]\n'
                  f'      {tr.reason}\n')
            continue
        guard = tr.stages.get("guard")
        if guard and guard.get("action") == "handoff":
            # a guard turn never reaches the safety head, so there is no safety stage
            print(f'"{text}"\n'
                  f'   guard   {guard["family"]} (matched {guard["matched"]!r}) — '
                  f'models bypassed, {guard["latency_ms"]:.2f} ms of rule time\n'
                  f'   => {tr.decision} {tr.tool or ""}  [{tr.total_ms:.0f} ms total]\n'
                  f'      {tr.reason}\n')
            continue

        s = tr.stages["safety"]
        line = (f'"{text}"\n'
                f'   safety  p_refuse={s["p_refuse"]:.3f} band={s["band"]} '
                f'({s["latency_ms"]:.0f} ms)')
        if s.get("overridden_by_guard"):
            line += (f'  [overridden by tier-0 {s["overridden_by_guard"]} guard, '
                     f'head said {s["overridden_p_refuse"]}]')
        if "intent" in tr.stages:
            i = tr.stages["intent"]
            line += (f'\n   intent  {i["intent"]} conf={i["confidence"]:.2f} '
                     f'(runner-up {i["runner_up"].get("intent")} '
                     f'{i["runner_up"].get("confidence")}) ({i["latency_ms"]:.0f} ms)')
        if "tier3" in tr.stages:
            t3 = tr.stages["tier3"]
            if t3.get("available"):
                line += (f'\n   tier3   {t3["model"]} @ {t3["provider"]} -> {t3["intent"]} '
                         f'safe={t3["safe"]} ({t3["latency_ms"]:.0f} ms, '
                         f'{t3["prompt_tokens"]}+{t3["completion_tokens"]} tok, '
                         f'${t3["cost_usd"]:.8f})')
            else:
                line += (f'\n   tier3   unavailable: {t3.get("error", "?")[:70]}'
                         f' ({t3.get("latency_ms")} ms)')
        line += f'\n   => {tr.decision} {tr.tool or ""}  [{tr.total_ms:.0f} ms total]'
        print(line)
        print(f'      {tr.reason}\n')

    if args.json:
        out = ROOT / "report" / "kiosk_traces.jsonl"
        out.write_text("\n".join(json.dumps(t, ensure_ascii=False) for t in traces) + "\n")
        print(f"wrote {out}")


if __name__ == "__main__":
    main()
