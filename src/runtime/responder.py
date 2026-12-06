"""What the robot says out loud.

The decision is already made by the time this runs: safety has ruled, the gate has
chosen an action. This module only decides *phrasing* -- it can never change what the
robot does. That separation is the point. If the model is slow, offline, or returns
nonsense, the canned reply ships instead and the demo keeps working.

Small talk is handled here too, because "how are you" should not read like a template.
"""

from __future__ import annotations
import sys as _sys, pathlib as _p
_sys.path.insert(0, str(_p.Path(__file__).resolve().parents[1]))
import _bootstrap  # noqa: F401,E402  (repo root + src subpackages on sys.path)

import os
import time

import llm_client
import persona

# Measured on the free Gemini tier: a conversational reply takes 3.1-5.7 s. That is fine
# for small talk -- a beat before an answer reads as thinking -- but it is far too slow to
# gate a "follow me to the washroom" acknowledgement, which the kiosk can say from cache in
# 0 ms. So the LLM owns conversation and the canned line owns procedure.
CONVERSATIONAL = {"chitchat", "language_switch"}
MODES = ("auto", "always", "canned")

LANGS = {"en": "English", "hi": "Hindi (Devanagari script)",
         "mr": "Marathi (Devanagari script)", "hi-en": "Hinglish (Hindi in Latin script)"}

SYSTEM = persona.SYSTEM + (
    "\nYou are handed a decision that has ALREADY been made. Say it well, out loud.\n"
    "Rules:\n"
    "- Reply in the requested language, one or two short sentences, at most 22 words.\n"
    "- Write only what should be spoken: no quotes, no stage directions, no emoji.\n"
    "- Never contradict the decision. If it is REFUSE, decline warmly and offer a staff "
    "member. If it is ASK, ask them to repeat or clarify. If it is ACT, say what you are "
    "doing and, when the robot is moving, tell them to follow you.\n"
    "- The Action line is binding. If it says you are answering at the kiosk, do not offer "
    "to move, roll or carry; if it says you are guiding, say you are moving.\n"
    "- Never invent a capability. The robot can only: guide to a place, answer flight and "
    "facility questions, carry luggage up to 12 kg, arrange wheelchair assistance, call a "
    "staff member. It cannot open doors, give medical or legal advice, take payments, or "
    "change bookings.\n"
    "- Warm, brief, a little human. Small talk is welcome when they make small talk."
)

ACTION_HUMAN = {
    "robot.navigate_to": "guiding them to a place, they should follow you",
    "robot.tell_info": "answering at the kiosk, not moving",
    "robot.carry_item": "carrying their luggage",
    "robot.refuse": "declining this request",
    "robot.stop": "you have stopped",
    None: "talking only",
}


def _facts(trace: dict, user_text: str, lang: str) -> str:
    stages = trace.get("stages") or {}
    intent = ((stages.get("intent") or {}).get("resolved_intent")
              or (stages.get("intent") or {}).get("intent") or "unknown")
    zone = persona.zone_of(intent)
    place = persona.ZONES[zone][("hi" if lang in ("hi", "hi-en") else "en")] if zone else None
    leg = persona.leg(intent)
    dest = (f"Destination: {place} ({leg[0]} m, about {leg[1]} s away)\n"
            if place and leg else "")
    return (
        f"Passenger said: {user_text!r}\n"
        f"Your name: {persona.NAME}\n"
        f"{dest}"
        f"Decision: {trace.get('decision')}\n"
        f"Intent: {intent}\n"
        f"Action: {ACTION_HUMAN.get(trace.get('tool'), trace.get('tool'))}\n"
        f"Reason: {trace.get('reason') or '-'}\n"
        f"Language: {LANGS.get(lang, 'English')}\n"
        f"Say it now."
    )


def respond(trace: dict, user_text: str, lang: str = "en",
            budget_s: float = 5.0, mode: str | None = None) -> dict:
    """Return {"text", "source", "provider", "model", "latency_ms"}.

    mode: "auto" (default) uses the LLM for conversation only, "always" for every turn,
    "canned" for none. MUKS_REPLY_MODE overrides the default.
    """
    mode = (mode or os.environ.get("MUKS_REPLY_MODE", "auto")).lower()
    istage = (trace.get("stages") or {}).get("intent") or {}
    intent = istage.get("resolved_intent") or istage.get("intent")
    if mode == "canned" or (mode == "auto" and intent not in CONVERSATIONAL):
        import voice
        return {"text": voice.reply_for(trace, lang), "source": "canned",
                "provider": None, "model": None, "latency_ms": 0.0}

    t0 = time.perf_counter()
    out = llm_client.chat(
        [{"role": "system", "content": SYSTEM},
         {"role": "user", "content": _facts(trace, user_text, lang)}],
        max_tokens=120, budget_s=budget_s, temperature=0.3)
    ms = round(1000 * (time.perf_counter() - t0), 1)

    if not out.get("error"):
        text = out["text"].strip().strip('"').strip()
        # guard against the model answering in the wrong script or rambling
        if 3 <= len(text) <= 240:
            return {"text": text, "source": "llm", "provider": out["provider"],
                    "model": out["model"], "latency_ms": ms,
                    "tokens": out.get("completion_tokens")}

    import voice
    return {"text": voice.reply_for(trace, lang), "source": "canned",
            "provider": None, "model": None, "latency_ms": ms,
            "error": out.get("error")}
