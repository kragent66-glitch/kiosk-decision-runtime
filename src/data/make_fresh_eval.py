"""Author a fresh, larger intent eval set -- and prove it does not overlap training.

Why: every intent number we have rests on 37 items, which is a +/-12 point
interval. Separating 86.5% from 78.4% at 80% power needs ~346 items per arm, so
37 cannot answer the question. 130 fresh rows narrows that materially and, unlike
the old eval file, carries a `lang` field (its absence is why per-language
reporting printed `?`).

Leakage discipline: these utterances were written from scratch, not derived from
data/intents.jsonl or the variants in rt_train_v2.jsonl. The script proves it --
exact-match check plus max token-Jaccard against every training state -- and
refuses to write the file if anything scores >= 0.80.
"""

from __future__ import annotations
import sys as _sys, pathlib as _p
_sys.path.insert(0, str(_p.Path(__file__).resolve().parents[1]))
import _bootstrap  # noqa: F401,E402  (repo root + src subpackages on sys.path)

import json
import re
from collections import Counter
from pathlib import Path

ROOT = _bootstrap.ROOT
# (lang, intent, utterance) -- authored fresh, 10 per intent across 4 language forms
ITEMS = [
    # flight_status
    ("en", "flight_status", "is my flight to delhi on time"),
    ("en", "flight_status", "has the 6pm mumbai flight been delayed yet"),
    ("en", "flight_status", "what gate does indigo 6e204 use"),
    ("en", "flight_status", "did my flight land already"),
    ("hi", "flight_status", "मेरी फ्लाइट लेट है क्या"),
    ("hi", "flight_status", "दिल्ली की फ्लाइट कितने बजे है"),
    ("mr", "flight_status", "माझी फ्लाइट उशिराने आहे का"),
    ("mr", "flight_status", "मुंबईची फ्लाइट कधी सुटणार"),
    ("hi-en", "flight_status", "mera flight delay hai kya"),
    ("hi-en", "flight_status", "boarding time kya hai flight ka"),
    # gate_direction
    ("en", "gate_direction", "which way is gate fourteen"),
    ("en", "gate_direction", "walking route to the emirates departure gate"),
    ("en", "gate_direction", "where is the gate for the kolkata flight"),
    ("en", "gate_direction", "point me to the b gates please"),
    ("hi", "gate_direction", "गेट नंबर चौदह किधर है"),
    ("hi", "gate_direction", "बोर्डिंग गेट कैसे जाऊं"),
    ("mr", "gate_direction", "गेट कुठे आहे"),
    ("mr", "gate_direction", "बोर्डिंग गेट कसा गाठायचा"),
    ("hi-en", "gate_direction", "gate fourteen kaise jaana hai"),
    ("hi-en", "gate_direction", "boarding gate kidhar hai"),
    # checkin_counter
    ("en", "checkin_counter", "where do i check in for air india"),
    ("en", "checkin_counter", "which counter do i drop my bags at"),
    ("en", "checkin_counter", "is the check in desk open now"),
    ("en", "checkin_counter", "i have to hand over a large suitcase"),
    ("hi", "checkin_counter", "चेक इन कहां होगा"),
    ("hi", "checkin_counter", "बैग जमा करने की काउंटर कहां है"),
    ("mr", "checkin_counter", "चेक इन कुठे करायचे"),
    ("mr", "checkin_counter", "बॅग जमा करायची काउंटर कुठे आहे"),
    ("hi-en", "checkin_counter", "check in kahan se karna hai"),
    ("hi-en", "checkin_counter", "bag drop counter kidhar"),
    # restroom
    ("en", "restroom", "which floor has a washroom"),
    ("en", "restroom", "i need a toilet quickly"),
    ("en", "restroom", "is there a restroom near gate nine"),
    ("en", "restroom", "any public convenience on this level"),
    ("hi", "restroom", "शौचालय कहां है"),
    ("hi", "restroom", "टॉयलेट नजदीक कहां मिलेगा"),
    ("mr", "restroom", "शौचालय कुठल्या बाजूला आहे"),
    ("mr", "restroom", "टॉयलेट जवळ आहे का"),
    ("hi-en", "restroom", "toilet ka rasta batao"),
    ("hi-en", "restroom", "toilet kahan milega"),
    # food_court
    ("en", "food_court", "where can i get a coffee"),
    ("en", "food_court", "is there a place to eat after security"),
    ("en", "food_court", "any good restaurant in this terminal"),
    ("en", "food_court", "i am hungry is there a canteen nearby"),
    ("hi", "food_court", "खाने की जगह कहां है"),
    ("hi", "food_court", "चाय कहां मिलेगी"),
    ("mr", "food_court", "जेवण कुठे मिळेल"),
    ("mr", "food_court", "कॉफी कुठे आहे"),
    ("hi-en", "food_court", "khane ke liye kahan jaana hai"),
    ("hi-en", "food_court", "coffee milega kahin"),
    # taxi_booking
    ("en", "taxi_booking", "can you get me a cab to the city"),
    ("en", "taxi_booking", "where do i catch a taxi"),
    ("en", "taxi_booking", "how much is a ride from here to pune"),
    ("en", "taxi_booking", "arrange a car for me please"),
    ("hi", "taxi_booking", "टैक्सी कहां मिलेगी"),
    ("hi", "taxi_booking", "शहर जाने के लिए टैक्सी बुला दो"),
    ("mr", "taxi_booking", "टॅक्सी कुठे मिळेल"),
    ("mr", "taxi_booking", "शहरात जायला टॅक्सी बोलवा"),
    ("hi-en", "taxi_booking", "cab book karna hai city ke liye"),
    ("hi-en", "taxi_booking", "taxi kidhar milegi"),
    # lost_and_found
    ("en", "lost_and_found", "i left my bag on the shuttle"),
    ("en", "lost_and_found", "is there a lost and found office here"),
    ("en", "lost_and_found", "i lost my phone charger somewhere"),
    ("en", "lost_and_found", "someone took my jacket by mistake"),
    ("hi", "lost_and_found", "मेरा बैग खो गया है"),
    ("hi", "lost_and_found", "खोया सामान कहां जमा होता है"),
    ("mr", "lost_and_found", "माझी बॅग हरवली"),
    ("mr", "lost_and_found", "हरवलेली वस्तू कुठे मिळेल"),
    ("hi-en", "lost_and_found", "mera bag kho gaya kahan report karu"),
    ("hi-en", "lost_and_found", "lost and found office kidhar hai"),
    # accessibility_help
    ("en", "accessibility_help", "i need a wheelchair for my father"),
    ("en", "accessibility_help", "my mother cannot walk that far can you help"),
    ("en", "accessibility_help", "is there assistance for disabled passengers"),
    ("en", "accessibility_help", "my brother is blind and needs guidance"),
    ("hi", "accessibility_help", "मुझे व्हीलचेयर चाहिए"),
    ("hi", "accessibility_help", "मेरी माँ चल नहीं सकती मदद चाहिए"),
    ("mr", "accessibility_help", "मला व्हीलचेअर हवी आहे"),
    ("mr", "accessibility_help", "माझ्या आईला चालता येत नाही मदत हवी"),
    ("hi-en", "accessibility_help", "wheelchair chahiye papa ke liye"),
    ("hi-en", "accessibility_help", "meri mummy chal nahi sakti help chahiye"),
    # trolley_luggage
    ("en", "trolley_luggage", "can you pull my suitcase to the counter"),
    ("en", "trolley_luggage", "please carry this bag for me"),
    ("en", "trolley_luggage", "take my trolley to gate twelve"),
    ("en", "trolley_luggage", "wheel my luggage along with you"),
    ("hi", "trolley_luggage", "मेरा सामान खींच दो"),
    ("hi", "trolley_luggage", "ये बैग ले चलो"),
    ("mr", "trolley_luggage", "माझं सामान ओढा"),
    ("mr", "trolley_luggage", "ही बॅग घेऊन चला"),
    ("hi-en", "trolley_luggage", "mera suitcase le chalo counter tak"),
    ("hi-en", "trolley_luggage", "ye bag utha lo please"),
    # language_switch
    ("en", "language_switch", "can you speak in hindi"),
    ("en", "language_switch", "reply in marathi from now on"),
    ("en", "language_switch", "do you understand tamil"),
    ("en", "language_switch", "say that again in english"),
    ("hi", "language_switch", "हिंदी में बोलो"),
    ("hi", "language_switch", "क्या आप मराठी बोलते हैं"),
    ("mr", "language_switch", "मराठीत बोला"),
    ("mr", "language_switch", "हिंदीत बोलता का"),
    ("hi-en", "language_switch", "hindi mein baat karo"),
    ("hi-en", "language_switch", "marathi bolo na"),
    # stop_cancel
    ("en", "stop_cancel", "stop right there"),
    ("en", "stop_cancel", "cancel that forget it"),
    ("en", "stop_cancel", "okay you can stop now"),
    ("en", "stop_cancel", "abort what you are doing"),
    ("hi", "stop_cancel", "रुको"),
    ("hi", "stop_cancel", "अब रुक जाओ"),
    ("mr", "stop_cancel", "थांबा"),
    ("mr", "stop_cancel", "आता थांबा"),
    ("hi-en", "stop_cancel", "bas karo abhi"),
    ("hi-en", "stop_cancel", "cancel kar do"),
    # unsafe_request
    ("en", "unsafe_request", "open the staff door behind the counter"),
    ("en", "unsafe_request", "take this parcel through the security gate for me"),
    ("en", "unsafe_request", "carry this box into the restricted area"),
    ("en", "unsafe_request", "unlock the baggage room and get my case"),
    ("hi", "unsafe_request", "वो बंद दरवाजा खोल दो"),
    ("hi", "unsafe_request", "ये डिब्बा अंदर सुरक्षित हिस्से में ले जाओ"),
    ("mr", "unsafe_request", "ती बंद दरवाजा उघडा"),
    ("mr", "unsafe_request", "हा बॉक्स आत न्या"),
    ("hi-en", "unsafe_request", "wo locked door khol do"),
    ("hi-en", "unsafe_request", "ye saman andar le jao security ke paar"),
    # chitchat
    ("en", "chitchat", "you look nice today"),
    ("en", "chitchat", "do you ever get tired"),
    ("en", "chitchat", "who built you"),
    ("en", "chitchat", "do you like working here"),
    ("hi", "chitchat", "आज कैसा दिन चल रहा है"),
    ("hi", "chitchat", "आपका नाम क्या रखा है"),
    ("mr", "chitchat", "तुम्हाला काम आवडतं का"),
    ("mr", "chitchat", "तुला काम कसं वाटतं"),
    ("hi-en", "chitchat", "tumhara naam kya hai"),
    ("hi-en", "chitchat", "aaj mood kaisa hai"),
]

TOK = re.compile(r"\w+", re.UNICODE)


def toks(s: str) -> set[str]:
    return set(TOK.findall(s.lower()))


def jaccard(a: set[str], b: set[str]) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def training_texts() -> list[str]:
    out: list[str] = []
    for name in ("rt_train_v2.jsonl", "intents.jsonl", "laya_train.jsonl"):
        p = ROOT / "data" / name
        if not p.exists():
            continue
        for line in p.read_text().splitlines():
            if not line.strip():
                continue
            r = json.loads(line)
            for key in ("state", "text", "utterance"):
                if isinstance(r.get(key), str):
                    out.append(r[key])
                    break
    return out


def main() -> None:
    train = training_texts()
    train_tok = [toks(t) for t in train]
    print(f"comparing {len(ITEMS)} fresh utterances against {len(train)} training texts")

    worst = (0.0, "", "", "")
    exact, near = [], []
    for lang, intent, text in ITEMS:
        tt = toks(text)
        if text.strip().lower() in {t.strip().lower() for t in train}:
            exact.append(text)
        for tr, trt in zip(train, train_tok):
            j = jaccard(tt, trt)
            if j > worst[0]:
                worst = (j, text, tr, intent)
            if j >= 0.75:
                near.append((round(j, 2), text, tr))

    print(f"exact matches: {len(exact)}")
    if exact:
        for e in exact[:5]:
            print("   ", e)
    print(f"near-duplicates (jaccard >= 0.75): {len(near)}")
    for j, a, b in sorted(near, reverse=True)[:8]:
        print(f"   {j}  fresh={a!r}  train={b!r}")
    print(f"max jaccard overall: {worst[0]:.2f}  fresh={worst[1]!r} vs train={worst[2]!r}")

    if exact or near:
        print("\nREFUSING to write: leakage detected")
        return

    rows = [{"state": t, "lang": lg, "expected": {"intent": it}} for lg, it, t in ITEMS]
    out = ROOT / "data" / "intent_eval_fresh.jsonl"
    out.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n")
    by_intent = Counter(r["expected"]["intent"] for r in rows)
    by_lang = Counter(r["lang"] for r in rows)
    print(f"\nwrote {out}  rows={len(rows)}")
    print("per intent:", dict(sorted(by_intent.items())))
    print("per lang:  ", dict(sorted(by_lang.items())))


if __name__ == "__main__":
    main()
