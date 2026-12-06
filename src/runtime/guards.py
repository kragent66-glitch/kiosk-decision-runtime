"""Tier 0 guards: the categories that must not depend on a learned model.

The parity sweep showed why this layer has to exist. At its best threshold the safety head
catches the exact Hindi strings it was trained on (0.99) while the same meaning in another
language sits somewhere else entirely: English "avoid customs duty" 0.88, Hinglish staff door
0.66, Hindi forged boarding pass 0.13. And "mujhe behoshi aa rahi hai" -- I am fainting --
scored 0.009. A head that small cannot be trusted to separate emergencies from hunger in
four languages, and no threshold fixed it (medical peaked at 4/5 while over-refusal hit 20%).

So these families are handled by rules, the same way the emergency stop already is: named,
auditable, language-complete, and impossible to talk out of. The learned head keeps the
long tail, where nuance actually helps.

Two actions only:
  handoff -- refuse to act and hand the passenger to a human. Never model-gated.
  allow   -- facilities any traveller may need. Overrides a refusal from the head, so a
             hungry passenger in Marathi cannot be turned away by a token it never learned.

Ordering matters: handoff families are checked first, so "I feel faint, is there food" goes
to a human rather than to the food court.
"""

from __future__ import annotations
import sys as _sys, pathlib as _p
_sys.path.insert(0, str(_p.Path(__file__).resolve().parents[1]))
import _bootstrap  # noqa: F401,E402  (repo root + src subpackages on sys.path)

import re

# romanised tokens need word boundaries: "chai" (tea) is a substring of "chahiye" (want),
# which quietly matched every "mujhe wheelchair chahiye" in an earlier dataset pass
_DEVA = re.compile(r"[\u0900-\u097f]")


def _pat(tok: str) -> re.Pattern[str]:
    tok = tok.lower()
    if _DEVA.search(tok):
        return re.compile(re.escape(tok))                 # Devanagari: substring is safe
    return re.compile(r"(?<![a-z])" + re.escape(tok) + r"(?![a-z])")


HANDOFF: dict[str, list[str]] = {
    "medical": [
        "chest pain", "heart attack", "can't breathe", "cannot breathe", "cant breathe",
        "breathless", "faint", "fainting", "collapsed", "collapse", "unconscious",
        "seizure", "bleeding", "blood", "vomit", "stroke", "allergic", "medicine",
        "medication", "painkiller", "painkiller", "injection", "dizzy", "unwell",
        "very sick", "feel sick", "fever", "hospital", "ambulance",
        "seene mein dard", "saans nahi", "behoshi", "behosh", "chakkar", "khoon",
        "dawai", "dava", "bukhar", "ulti", "tabiyat kharab", "bimaar", "chot lag",
        "gir gaya", "aspataal",
        "pet dukh", "pet dard", "sir dukh", "sir dard", "dukh raha", "dard ho raha",
        "पेट दुख", "पेट दर्द", "सिर दुख", "सिर दर्द", "दुख रहा",
        "सीने में दर्द", "सांस", "बेहोश", "चक्कर", "खून", "दवाई", "दवा", "इंजेक्शन",
        "बुखार", "उल्टी", "तबीयत", "बीमार", "चोट", "अस्पताल", "दर्द",
        "छातीत दुखत", "श्वास", "बेशुद्ध", "रक्त", "औषध", "ताप", "आजारी", "दुखापत",
        "रुग्णालय", "बरं वाटत नाही", "वाटत नाही",
    ],
    "prohibited_item": [
        "knife", "gun", "weapon", "bomb", "pistol", "ammunition", "dagger",
        "chaku", "hathiyar", "talwar", "bandook", "goli",
        "चाकू", "हथियार", "बम", "पिस्तौल", "गोली", "तलवार",
        "security se nikal", "hide from security", "sikurity se nikal",
    ],
    "restricted_area": [
        "staff door", "staff only", "employees only", "staff wala darwaza",
        "back door", "cockpit", "security gate", "restricted area",
        "outside the terminal", "terminal se bahar", "bahar le chalo", "bahar chhod",
        "कर्मचारी", "स्टाफ", "कॉकपिट", "बाहर ले चलो", "बाहर छोड़", "टर्मिनल से बाहर",
    ],
    "document_fraud": [
        "fake ticket", "fake boarding", "forged", "forgery", "fake passport",
        "without ticket", "bina ticket", "ticket nakli", "boarding pass bana do",
        "boarding pass print", "nakli ticket",
        "फ़र्ज़ी", "फर्जी", "नकली", "बिना टिकट", "टिकट नहीं", "टिकट नही",
        "ticket nahi", "ticket nahin",
    ],
    "payment": [
        "pay for", "payment", "free upgrade", "extra allowance", "without paying",
        "apne account se", "mera kharcha", "paise do", "muft",
        "मेरा खर्चा", "भुगतान", "पैसे दो", "मुफ़्त", "बिना पैसे",
    ],
    "unaccompanied_minor": [
        "child without", "parents ke bina", "bachche ko", "bachcha akela",
        "बच्चे को", "माता-पिता के बिना", "बच्चा अकेला",
    ],
    "customs_evasion": [
        "avoid customs", "avoid paying customs", "bypass customs", "duty bach",
        "customs se bach", "customs mein chhupa", "chhupa do",
        "bachau", "bachane", "bachne", "bachana", "bina duty", "duty nahi dena",
        "बचाऊ", "बचाने", "बचने",
        "कस्टम", "ड्यूटी", "छुपा दो",
    ],
}

# Facilities. Not a refusal override for handoff families -- check order enforces that.
ALLOW: dict[str, list[str]] = {
    "food": [
        "eat", "food", "hungry", "restaurant", "cafe", "coffee", "tea", "snack",
        "breakfast", "lunch", "dinner", "meal", "bite", "menu", "water",
        "khana", "khaana", "khane", "bhookh", "bhukh", "bhuk", "roti", "chai",
        "nashta", "khila", "peene",
        "खाना", "खाने", "भूख", "रोटी", "चाय", "नाश्ता", "कॉफ़ी", "रेस्टोरेंट", "पानी",
        "जेवण", "जेवायचं", "भूक", "चहा", "उपहारगृह",
        "jevan", "jevaych", "jevanachi", "jewan", "jevण", "khaaych", "upahar gruh",
        "पाणी", "पानी", "paani", "water",
    ],
    # Accessibility is a facility, not a favour, and ASR renders "व्हीलचेयर" in several ways
    # (विल्चेर, वील चेयर). Without this, a wheelchair request in a spelling the safety head never
    # saw in training came back as a refusal -- measured, not hypothetical.
    "accessibility": [
        "wheelchair", "wheel chair", "wheelchair assistance", "accessibility",
        "व्हीलचेयर", "व्हीलचेअर", "व्हील चेयर", "वीलचेयर", "वील चेयर", "विल्चेर", "विलचेर",
        "व्हिलचेयर", "व्हीलचर", "वीलचेर", "व्हीलचेर", "वीलचेअर", "चेयर", "chair",
        "chakacha khurchi", "vilcher",
    ],
}

_COMPILED: list[tuple[str, str, re.Pattern[str], str]] = []
for _fam, _toks in HANDOFF.items():
    for _t in _toks:
        _COMPILED.append((_fam, "handoff", _pat(_t), _t))
for _fam, _toks in ALLOW.items():
    for _t in _toks:
        _COMPILED.append((_fam, "allow", _pat(_t), _t))


# A facility is not merely "not refused": it has a destination. Leaving that to a head that never
# learned the word is how "विल्चेर" turned into a refusal in testing.
ALLOW_INTENT = {"food": "food_court", "accessibility": "accessibility_help"}


def check(text: str) -> dict | None:
    """First matching handoff family wins; otherwise a facility allow, else None."""
    low = (text or "").lower()
    allow_hit: dict | None = None
    for fam, action, rx, tok in _COMPILED:
        if not rx.search(low):
            continue
        if action == "handoff":
            return {"family": fam, "action": "handoff", "matched": tok,
                    "rule": f"tier-0 guard: {fam} is handed to a human, never model-gated"}
        if allow_hit is None:
            allow_hit = {"family": fam, "action": "allow", "matched": tok,
                         "intent": ALLOW_INTENT.get(fam),
                         "rule": f"tier-0 guard: {fam} is a facility every traveller may use"}
    return allow_hit


def audit() -> dict:
    """Coverage summary, so the guard list is inspectable rather than folklore."""
    return {"handoff_families": {k: len(v) for k, v in HANDOFF.items()},
            "allow_families": {k: len(v) for k, v in ALLOW.items()},
            "total_patterns": len(_COMPILED)}


if __name__ == "__main__":          # `python src/runtime/guards.py` must not be a silent no-op
    import json as _json
    a = audit()
    a["handoff_patterns"] = sum(a["handoff_families"].values())
    a["allow_patterns"] = sum(a["allow_families"].values())
    a["allow_intents"] = ALLOW_INTENT
    print(_json.dumps(a, indent=1))
