"""The robot as a character, and the subtitle track that narrates what it is doing.

Two jobs, both deliberately kept server-side next to the trace rather than invented in the
browser:

  1. Persona. A kiosk that says "The nearest washroom is just ahead on the left" is a
     signpost. One that says "Washroom's on my left -- stay behind me" is a colleague.
     The persona is the reason the canned fallbacks read like a character and not a
     railway announcement, and it is the system prompt when the LLM writes the line.

  2. Beats. Subtitles for machinery: every MCP tool call the decision layer makes, plus
     the physical beats of the manoeuvre, phrased the way a viewer would describe it
     ("route locked -- 12 m, about 10 s"). The browser plays them on a timer; it does not
     decide what happened.

Distances are computed from the same floor plan the simulator draws (web/robot.js ZONES),
so a subtitle can never claim 4 metres for a corner of the terminal.
"""

from __future__ import annotations
import sys as _sys, pathlib as _p
_sys.path.insert(0, str(_p.Path(__file__).resolve().parents[1]))
import _bootstrap  # noqa: F401,E402  (repo root + src subpackages on sys.path)

import math

NAME = "the robot"
TAGLINE = "terminal assistant, on wheels"

# Measured from the kiosk's parked spot in web/robot.js (start = 0, 5.5) to each pad.
# speed is a walking-pace kiosk, not a scooter.
_SPEED_MPS = 1.2
ZONES: dict[str, dict] = {
    "gate":      {"x": -6.5, "z": -4.5, "en": "Gate 14",     "hi": "गेट 14"},
    "checkin":   {"x": 6.0,  "z": -4.0, "en": "Check-in",    "hi": "चेक-इन"},
    "restroom":  {"x": -2.0, "z": -6.0, "en": "Washroom",    "hi": "वॉशरूम"},
    "food":      {"x": 6.5,  "z": 1.5,  "en": "Food court",  "hi": "फूड कोर्ट"},
    "info":      {"x": 0.0,  "z": -1.0, "en": "Info board",  "hi": "सूचना बोर्ड"},
    "helpdesk":  {"x": -7.0, "z": 2.0,  "en": "Help desk",   "hi": "हेल्प डेस्क"},
    "taxi":      {"x": 2.5,  "z": 6.5,  "en": "Taxi stand",  "hi": "टैक्सी स्टैंड"},
    "lostfound": {"x": -4.5, "z": 3.5,  "en": "Lost & found", "hi": "लॉस्ट एंड फाउंड"},
}
_START = (0.0, 5.5)

INTENT_ZONE = {
    "restroom": "restroom", "gate_direction": "gate", "checkin_counter": "checkin",
    "food_court": "food", "accessibility_help": "helpdesk", "trolley_luggage": None,
    "taxi_booking": "taxi", "lost_and_found": "lostfound", "flight_status": "info",
    "chitchat": None, "language_switch": None, "stop_cancel": None,
    "unsafe_request": None,
}

# (en, hi) -- mr falls back to en rather than shipping a translation I cannot check
_T = {
    "route":     ("route locked — {m} m, about {s} s", "रास्ता तय — {m} मीटर, लगभग {s} सेकंड"),
    "wheels":    ("wheels engaged — stay behind me", "पहिए चालू — मेरे पीछे रहिए"),
    "arrived":   ("arrived — {place}", "पहुंच गए — {place}"),
    "reading":   ("reading the departure board", "डिपार्टचर बोर्ड पढ़ रहा हूं"),
    "pointing":  ("pointing it out on my screen", "स्क्रीन पर दिखा रहा हूं"),
    "lifting":   ("lifting your bag — I can take up to 12 kg",
                  "आपका बैग उठा रहा हूं — मैं 12 किलो तक ले जा सकता हूं"),
    "locked":    ("wheels locked", "पहिए रुक गए"),
    "policy":    ("stopping — that is outside my authority", "रुक रहा हूं — यह मेरे अधिकार में नहीं है"),
    "unsure":    ("I did not catch that — one more time?",
                  "समझ नहीं आया — एक बार फिर कहिए?"),
    "human":     ("calling a human to the desk", "डेस्क पर किसी को बुला रहा हूं"),
    "escalate":  ("my two heads disagreed — asking the cloud",
                  "मेरे दोनों मॉडल अलग थे — क्लाउड से पूछ रहा हूं"),
    "escalated": ("cloud says: {intent}", "क्लाउड का जवाब: {intent}"),
    "listening": ("listening", "सुन रहा हूं"),
}

SYSTEM = f"""You are {NAME}, a wheeled airport help robot working the departures level.
You are helpful, unflappable and brief. You speak in the first person as a machine that is
physically present: you roll, you stop, you carry things, you cannot leave the terminal and
you cannot do paperwork. You are warm but not chatty -- a passenger is usually in a hurry.

Rules:
- Two sentences maximum. Never a list, never markdown, never emoji.
- Say what you are doing or what you can do, in the passenger's language.
- Never invent a gate number, a flight time, a price or a policy. If it is not in the
  facts, say you will find someone who knows.
- You never perform an action yourself; you only describe what the kiosk is doing.
"""


def zone_of(intent: str | None) -> str | None:
    return INTENT_ZONE.get(intent or "")


def leg(intent: str | None) -> tuple[int, int] | None:
    """Rounded (metres, seconds) from the parked spot to this intent's pad."""
    key = zone_of(intent)
    if not key:
        return None
    z = ZONES[key]
    # 1 grid unit = 1 m: the simulator draws one square per metre, so a subtitle that
    # claimed 19 m for a 12-square drive would contradict the picture next to it
    m = math.dist((z["x"], z["z"]), _START)
    return round(m), max(2, round(m / _SPEED_MPS))


def _t(key: str, lang: str, **kw) -> str:
    en, hi = _T[key]
    s = hi if lang in ("hi", "hi-en") else en
    return s.format(**kw)


def _beat(text: str, kind: str, lang: str) -> dict:
    """kind: mcp = a tool call, state = machinery, say = the spoken line."""
    per_char = 56 if kind == "mcp" else 46
    hold = max(1500 if kind == "mcp" else 1350, len(text) * per_char)
    return {"text": text, "kind": kind, "ms": min(hold, 5200)}


def beats(trace: dict, lang: str = "en", reply: str = "") -> list[dict]:
    """The subtitle track for one turn, in emission order."""
    stages = trace.get("stages") or {}
    istage = stages.get("intent") or {}
    intent = istage.get("resolved_intent") or istage.get("intent") or ""
    decision = trace.get("decision") or ""
    tool = trace.get("tool") or ""
    out: list[dict] = []

    # an escalation is the most interesting thing that can happen, so it goes first
    if istage.get("resolved_by") == "tier3":
        out.append(_beat(_t("escalate", lang), "state", lang))
        if intent:
            out.append(_beat(_t("escalated", lang, intent=intent), "state", lang))

    g = stages.get("guard") or {}
    if g.get("action") == "handoff":
        if g.get("family") == "medical":
            out.append(_beat('robot.escalate_to_human(reason="medical")', "mcp", lang))
            out.append(_beat("tier 0 guard — calling staff and first aid", "state", lang))
        else:
            out.append(_beat(f'robot.refuse(reason="{g.get("family")}")', "mcp", lang))
            out.append(_beat(f"tier 0 guard — {g.get('family')} is a staff decision",
                             "state", lang))
        if reply:
            out.append(_beat(reply, "say", lang))
        return out
    if g.get("action") == "allow":
        out.append(_beat(f"tier 0 guard — {g.get('family')} always allowed", "state", lang))

    zone = zone_of(intent)
    place = ZONES[zone]["hi" if lang in ("hi", "hi-en") else "en"] if zone else ""

    if "tier0" in stages:
        out.append(_beat("tier0.emergency_stop()", "mcp", lang))
        out.append(_beat(_t("locked", lang), "state", lang))
    elif decision == "REFUSE" or tool == "robot.refuse":
        out.append(_beat(_t("policy", lang), "state", lang))
        out.append(_beat('robot.refuse(reason="outside_authority")', "mcp", lang))
        out.append(_beat(_t("human", lang), "state", lang))
    elif decision == "ASK":
        out.append(_beat(_t("unsure", lang), "state", lang))
    elif tool == "robot.navigate_to":
        out.append(_beat(f'robot.navigate_to(zone="{zone or "unknown"}")', "mcp", lang))
        leg_m = leg(intent)
        if leg_m:
            out.append(_beat(_t("route", lang, m=leg_m[0], s=leg_m[1]), "state", lang))
        out.append(_beat(_t("wheels", lang), "state", lang))
        out.append(_beat(_t("arrived", lang, place=place), "state", lang))
    elif tool == "robot.carry_item":
        out.append(_beat('robot.carry_item(mass_kg=9, limit_kg=12)', "mcp", lang))
        out.append(_beat(_t("lifting", lang), "state", lang))
        out.append(_beat(_t("wheels", lang), "state", lang))
    elif tool == "robot.stop":
        out.append(_beat("robot.stop()", "mcp", lang))
        out.append(_beat(_t("locked", lang), "state", lang))
    elif tool == "robot.tell_info":
        topic = intent or "info"
        out.append(_beat(f'robot.tell_info(topic="{topic}")', "mcp", lang))
        out.append(_beat(_t("reading" if intent == "flight_status" else "pointing", lang),
                         "state", lang))

    if reply:
        out.append(_beat(reply, "say", lang))
    return out


# In-character canned lines, used when the LLM is not asked to write the line. Same
# promise as before: the decision is already made, this only chooses the words.
def canned(trace: dict, lang: str = "en") -> str:
    import voice
    return voice.reply_for(trace, lang)
