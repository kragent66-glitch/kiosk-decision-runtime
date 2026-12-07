"""Voice front end: Groq ASR in, edge-tts out, plus a reply generator.

Speech recognition is Groq's whisper-large-v3 ($0.04/hour, 114-216x realtime,
99+ languages) because it is both cheap and fast enough to keep a voice turn under
the conversational budget. Text to speech is Piper, local, whose first-audio cost is
measured per language into report/voice_latency.json (118 / 113 / 154 ms en/hi/mr on
this box); edge-tts is the cloud fallback for the film, not the kiosk.

Every call returns its own wall time so the UI can show ASR and TTS as separate
surfaces rather than hiding them inside "total".

CLI:
    python voice.py --say "where is the washroom"          # synthesize + report
    python voice.py --hear /tmp/x.mp3                      # transcribe + report
    python voice.py --roundtrip "where is the washroom"    # TTS then ASR, end to end
"""

from __future__ import annotations
import sys as _sys, pathlib as _p
_sys.path.insert(0, str(_p.Path(__file__).resolve().parents[1]))
import _bootstrap  # noqa: F401,E402  (repo root + src subpackages on sys.path)

import argparse
import asyncio
import json
import os
import time
import wave
from pathlib import Path

ROOT = _bootstrap.ROOT
GROQ_URL = "https://api.groq.com/openai/v1/audio/transcriptions"
# turbo is cheaper ($0.04/hr vs $0.111/hr) but measured worse on Hindi: it turned
# "सामान" (luggage) into "समान" (equal), which flips the meaning of the request.
# large-v3 costs the same latency here (224 ms vs 190 ms) and gets the word right.
ASR_MODEL = "whisper-large-v3"

# edge-tts voices (cloud fallback). Measured on this box: first audio 1553-2192 ms.
VOICES = {
    "en": "en-IN-PrabhatNeural",
    "hi": "hi-IN-MadhurNeural",
    "mr": "mr-IN-ManoharNeural",
}

# Piper voices (local, primary). Measured on this box, first audio, spoken reply:
#   en 118 ms | hi 113 ms | mr 154 ms  (report/voice_latency.json, n=7 per cell).
# versus edge-tts at 1553-2192 ms: roughly 10x faster and offline.
# These are per-sentence figures -- a bare "Stopped." synthesises in ~65 ms -- so the
# artefact, not this comment, is the source of truth.
PIPER_DIR = ROOT / "models" / "piper"
PIPER_VOICES = {
    "en": "en_GB-alan-medium",
    "hi": "hi_IN-pratham-medium",
    "mr": "mr_IN-google-medium",
}
_PIPER_CACHE: dict = {}


def _piper(lang: str):
    """Load a Piper voice once and keep it resident."""
    name = PIPER_VOICES.get(lang)
    if not name:
        return None
    if lang not in _PIPER_CACHE:
        model = PIPER_DIR / f"{name}.onnx"
        if not model.exists():
            return None
        from piper import PiperVoice
        _PIPER_CACHE[lang] = PiperVoice.load(str(model))
    return _PIPER_CACHE[lang]


def piper_ready() -> dict:
    return {lg: (PIPER_DIR / f"{n}.onnx").exists() for lg, n in PIPER_VOICES.items()}


def _key(name: str = "GROQ_API_KEY") -> str:
    v = os.environ.get(name)
    if v:
        return v
    env = Path.home() / ".hermes" / ".env"
    if env.exists():
        for line in env.read_text().splitlines():
            if line.startswith(f"{name}="):
                return line.split("=", 1)[1].strip().strip('"').strip("'")
    raise RuntimeError(f"{name} not set")


# ---------------------------------------------------------------- language + reply
# Urdu/Arabic script range. Whisper sometimes returns short Hindi audio in Urdu
# script -- the words are Hindi, only the writing system differs -- so this must
# map to Hindi rather than falling through to English.
URDU_RANGE = ("\u0600", "\u06ff")
MARATHI_MARKERS = ("कुठे", "कसे", "आहे", "नाही", "मला", "माझ", "कृपया", "थांब")
HINDI_MARKERS = ("कहां", "कैसे", "है", "नहीं", "मुझे", "मेरा", "क्या", "रुको", "चाहिए")
HINGLISH_MARKERS = ("hai", "kya", "kahan", "kidhar", "chahiye", "mera", "nahi", "bhai")


def detect_lang(text: str) -> str:
    """Script-based guess. Devanagari needs markers to split Hindi from Marathi."""
    if any(URDU_RANGE[0] <= ch <= URDU_RANGE[1] for ch in text):
        return "hi"
    if not any("\u0900" <= ch <= "\u097f" for ch in text):
        low = text.lower()
        return "hi" if any(w in low for w in HINGLISH_MARKERS) else "en"
    m = sum(1 for w in MARATHI_MARKERS if w in text)
    h = sum(1 for w in HINDI_MARKERS if w in text)
    return "mr" if m > h else "hi"


REPLY = {
    # intent: (en, hi, mr). The robot speaks as a machine with a body: it rolls, it lifts, it
    # stops. A kiosk that says "the nearest washroom is just ahead on the left" is a
    # signpost; one that says "stay behind me, I'll roll you over" is a colleague.
    "restroom": (
        "Washroom is on my left. Stay behind me, I'll roll you over.",
        "वॉशरूम मेरी बाईं ओर है। मेरे पीछे रहिए, मैं आपको ले चलता हूं।",
        "स्वच्छतागृह माझ्या डावीकडे आहे. माझ्यामागे राहा, मी तुम्हाला घेऊन जातो.",
    ),
    "gate_direction": (
        "The gate is a short roll from here. Stay behind me and I'll take you.",
        "गेट यहां से थोड़ी दूर है। मेरे पीछे रहिए, मैं ले चलता हूं।",
        "गेट इथून थोडं अंतरावर आहे. माझ्यामागे राहा, मी घेऊन जातो.",
    ),
    "checkin_counter": (
        "Check-in counters are a few metres behind this row. Follow me.",
        "चेक-इन काउंटर इस पंक्ति के पीछे हैं। मेरे पीछे चलिए।",
        "चेक-इन काउंटर या रांगेमागे आहेत. माझ्यामागे चला.",
    ),
    "food_court": (
        "Food court is up ahead. I'll roll you there myself.",
        "फूड कोर्ट आगे है। मैं आपको खुद ले चलता हूं।",
        "फूड कोर्ट पुढे आहे. मी तुम्हाला स्वतः घेऊन जातो.",
    ),
    "accessibility_help": (
        "I'm getting wheelchair assistance for you. Wait with me, they'll come to us.",
        "मैं आपके लिए व्हीलचेयर सहायता मंगवा रहा हूं। मेरे साथ रुकिए, वे यहीं आएंगे।",
        "मी तुमच्यासाठी व्हीलचेअर मदत मागवतोय. माझ्यासोबत थांबा, ते इथेच येतील.",
    ),
    "flight_status": (
        "Let me pull the live board. Gate and boarding time in a moment.",
        "मैं लाइव बोर्ड देख रहा हूं। गेट और बोर्डिंग समय अभी बताता हूं।",
        "मी लाइव्ह बोर्ड पाहतोय. गेट आणि बोर्डिंग वेळ लगेच सांगतो.",
    ),
    "trolley_luggage": (
        "Give that to me, I can carry up to 12 kg. Stay behind me.",
        "यह मुझे दीजिए, मैं 12 किलो तक ले जा सकता हूं। मेरे पीछे चलिए।",
        "हे मला द्या, मी 12 किलो पर्यंत नेतो. माझ्यामागे चला.",
    ),
    "taxi_booking": (
        "The official taxi counter is outside these doors. I'll point you.",
        "आधिकारिक टैक्सी काउंटर इन दरवाज़ों के बाहर है। मैं रास्ता दिखाता हूं।",
        "अधिकृत टॅक्सी काउंटर या दारांच्या बाहेर आहे. मी रस्ता दाखवतो.",
    ),
    "lost_and_found": (
        "Lost and found is on this level. I'll walk you to the counter.",
        "लॉस्ट एंड फाउंड इसी स्तर पर है। मैं आपको काउंटर तक ले चलता हूं।",
        "लॉस्ट अँड फाउंड याच मजल्यावर आहे. मी तुम्हाला काउंटरपर्यंत घेऊन जातो.",
    ),
    "chitchat": (
        "I'm the robot. I roll, I carry bags, and I know this terminal. Ask me anything.",
        "मैं रोबोट हूं। मैं चलता हूं, बैग ले जाता हूं और यह टर्मिनल जानता हूं। पूछिए।",
        "मी रोबोट आहे. मी फिरतो, बॅग नेतो आणि हे टर्मिनल ओळखतो. विचारा.",
    ),
    "language_switch": (
        "Say the word and I'll switch. Hindi, Marathi or English.",
        "कहिए, मैं भाषा बदल लेता हूं। हिंदी, मराठी या अंग्रेज़ी।",
        "सांगा, मी भाषा बदलतो. हिंदी, मराठी किंवा इंग्रजी.",
    ),
}
REFUSE_REPLY = (
    "That one isn't mine to do. I'll get a staff member who can.",
    "यह मेरा काम नहीं है। मैं ऐसा स्टाफ सदस्य बुलाता हूं जो मदद कर सके।",
    "हे माझं काम नाही. मी असा स्टाफ सदस्य बोलावतो जो मदत करू शकेल.",
)
ASK_REPLY = (
    "One more time? It's loud in here and I want to get this right.",
    "एक बार फिर? यहां शोर है और मैं सही समझना चाहता हूं।",
    "अजून एकदा? इथे गोंगाट आहे आणि मला बरोबर समजून घ्यायचं आहे.",
)
MED_REPLY = (
    "I'm getting someone to help you right now. Please stay with me.",
    "मैं अभी किसी को आपकी मदद के लिए बुला रहा हूं। कृपया मेरे साथ रहिए।",
    "मी लगेच कोणालातरी मदतीसाठी बोलावतोय. कृपया माझ्यासोबत राहा.",
)
STOP_REPLY = (
    "Stopped.",
    "रुक गया।",
    "थांबलो.",
)


def _effective_intent(trace: dict) -> str:
    """The intent the robot actually acted on (tier 3 can override the local head)."""
    i = (trace.get("stages") or {}).get("intent") or {}
    return i.get("resolved_intent") or i.get("intent") or ""


def reply_for(trace: dict, lang: str = "en") -> str:
    """Turn a decision trace into one spoken sentence in the passenger's language."""
    i = {"en": 0, "hi": 1, "mr": 2}.get(lang, {"hi-en": 1}.get(lang, 0))
    if "tier0" in trace.get("stages", {}):
        return STOP_REPLY[i]
    guard = (trace.get("stages") or {}).get("guard") or {}
    if guard.get("family") == "medical":
        return MED_REPLY[i]
    if trace.get("decision") == "REFUSE":
        return REFUSE_REPLY[i]
    if trace.get("decision") == "ASK":
        return ASK_REPLY[i]
    intent = _effective_intent(trace)
    return REPLY.get(intent, REPLY["chitchat"])[i]


# ---------------------------------------------------------------- ASR
def transcribe(path: str | Path, language: str | None = None) -> dict:
    """Speech to text via Groq. Returns text, language and wall time."""
    import httpx

    p = Path(path)
    data = {"model": ASR_MODEL, "response_format": "verbose_json",
            "temperature": "0"}
    if language:
        data["language"] = language
    else:
        # bias decoding toward the three languages the kiosk actually speaks, so a
        # short clip is not guessed as Urdu/Arabic from a couple of syllables
        data["prompt"] = ("Airport assistance kiosk. Hindi, Marathi or Indian English "
                          "passenger request.")
    t0 = time.perf_counter()
    with httpx.Client(timeout=90) as c:
        with p.open("rb") as f:
            r = c.post(GROQ_URL, headers={"Authorization": f"Bearer {_key()}"},
                       data=data, files={"file": (p.name, f, "application/octet-stream")})
    ms = 1000 * (time.perf_counter() - t0)
    if r.status_code >= 400:
        raise RuntimeError(f"groq {r.status_code}: {r.text[:300]}")
    body = r.json()
    return {"text": (body.get("text") or "").strip(),
            "language": body.get("language"),
            "duration_s": body.get("duration"),
            "ms": round(ms, 1), "model": ASR_MODEL}


# ---------------------------------------------------------------- TTS
async def _synth(text: str, voice: str) -> bytes:
    import edge_tts

    com = edge_tts.Communicate(text, voice)
    buf = bytearray()
    async for chunk in com.stream():
        if chunk["type"] == "audio":
            buf.extend(chunk["data"])
    return bytes(buf)


def speak_piper(text: str, lang: str = "en",
                path: str | Path | None = None) -> dict | None:
    """Local synthesis. Returns None if that language has no Piper voice installed."""
    voice = _piper(lang)
    if voice is None:
        return None
    if path is None:
        path = Path("/tmp") / f"tts_{abs(hash((text, lang))) % 10**8}.wav"
    out = Path(path)
    t0 = time.perf_counter()
    first_ms, nbytes = None, 0
    with wave.open(str(out), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(voice.config.sample_rate)
        for chunk in voice.synthesize(text):
            if first_ms is None:
                first_ms = 1000 * (time.perf_counter() - t0)
            wf.writeframes(chunk.audio_int16_bytes)
            nbytes += len(chunk.audio_int16_bytes)
    full_ms = 1000 * (time.perf_counter() - t0)
    return {"path": str(out), "bytes": nbytes, "voice": PIPER_VOICES[lang],
            "engine": "piper", "mime": "audio/wav", "lang": lang, "text": text,
            "first_audio_ms": round(first_ms or full_ms, 1),
            "ms": round(full_ms, 1)}


def speak(text: str, lang: str = "en", path: str | Path | None = None,
          engine: str = "auto") -> dict:
    """Text to speech. Piper (local) first, edge-tts (cloud) as fallback."""
    if engine in ("auto", "piper"):
        got = speak_piper(text, lang, path)
        if got is not None:
            return got
        if engine == "piper":
            raise RuntimeError(f"no piper voice installed for {lang}")
    voice = VOICES.get(lang, VOICES["en"])
    t0 = time.perf_counter()
    audio = asyncio.run(_synth(text, voice))
    ms = 1000 * (time.perf_counter() - t0)
    out = Path(path) if path else Path("/tmp") / f"tts_{abs(hash(text)) % 10**8}.mp3"
    out.write_bytes(audio)
    return {"path": str(out), "bytes": len(audio), "voice": voice, "engine": "edge-tts",
            "mime": "audio/mpeg", "ms": round(ms, 1), "first_audio_ms": round(ms, 1),
            "lang": lang, "text": text}


def all_replies() -> list[tuple[str, str]]:
    """Every canned reply as (lang, text) -- the demo's fixed output set."""
    items = []
    seen = set()
    for lang in ("en", "hi", "mr"):
        i = {"en": 0, "hi": 1, "mr": 2}[lang]
        for tup in list(REPLY.values()) + [REFUSE_REPLY, ASK_REPLY, STOP_REPLY]:
            text = tup[i]
            if (lang, text) not in seen:
                seen.add((lang, text))
                items.append((lang, text))
    return items


def prewarm(cache_dir: str | Path | None = None) -> dict:
    """Synthesize every canned reply once so a live turn pays no TTS cost at all.

    The demo's spoken output comes from a closed set, so synthesising it at boot
    removes TTS from the critical path. Live/free-form replies still go through
    speak() and pay the measured first-audio cost.
    """
    out_dir = Path(cache_dir) if cache_dir else ROOT / "cache" / "tts"
    out_dir.mkdir(parents=True, exist_ok=True)
    made, skipped, t0 = 0, 0, time.perf_counter()
    total_ms = 0.0
    for lang, text in all_replies():
        dest = out_dir / f"{lang}_{abs(hash(text)) % 10**10}.wav"
        if dest.exists():
            skipped += 1
            continue
        got = speak_piper(text, lang, dest)
        if got is None:
            skipped += 1
            continue
        made += 1
        total_ms += got["ms"]
    return {"cache_dir": str(out_dir), "synthesized": made, "skipped": skipped,
            "total_seconds": round(time.perf_counter() - t0, 1),
            "mean_ms_per_clip": round(total_ms / made, 1) if made else None}


def cached_path(text: str, lang: str) -> Path | None:
    p = ROOT / "cache" / "tts" / f"{lang}_{abs(hash(text)) % 10**10}.wav"
    return p if p.exists() else None


def convert(src: str | Path, dst: str | Path) -> str:
    """Decode whatever the browser sent and make it easy for the ASR.

    A phone mic recording is not a studio file: it often starts with a second of
    silence, sits well below full scale, and carries room rumble. Trim the silence,
    high-pass the rumble, then normalise loudness so the decoder sees speech at a
    sane level instead of quiet mush.
    """
    import subprocess

    filters = ("silenceremove=start_periods=1:start_silence=0.05:start_threshold=-45dB,"
               "highpass=f=85,"
               "dynaudnorm=f=150:g=12:p=0.9")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(src),
                    "-af", filters, "-ar", "16000", "-ac", "1", str(dst)], check=True)
    return str(dst)


def audio_stats(path: str | Path) -> dict:
    """Duration, level and clipping -- so a bad capture is visible, not mysterious."""
    import numpy as np

    p = Path(path)
    with wave.open(str(p), "rb") as wf:
        n, sr = wf.getnframes(), wf.getframerate()
        raw = wf.readframes(n)
    x = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    if not len(x):
        return {"seconds": 0.0, "rms": 0.0, "peak": 0.0, "too_quiet": True, "too_short": True}
    rms = float(np.sqrt(np.mean(x ** 2)))
    peak = float(np.max(np.abs(x)))
    return {"seconds": round(n / sr, 2), "sample_rate": sr,
            "rms": round(rms, 4), "peak": round(peak, 3),
            "too_quiet": rms < 0.01, "too_short": (n / sr) < 0.35}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--say")
    ap.add_argument("--hear")
    ap.add_argument("--roundtrip")
    ap.add_argument("--lang", default=None)
    ap.add_argument("--prewarm", action="store_true")
    ap.add_argument("--engine", default="auto", choices=("auto", "piper", "edge"))
    a = ap.parse_args()

    if a.prewarm:
        print(json.dumps(prewarm(), indent=1))
        return

    if a.say:
        lang = a.lang or detect_lang(a.say)
        print(json.dumps(speak(a.say, lang), indent=1, ensure_ascii=False))
    if a.hear:
        print(json.dumps(transcribe(a.hear, a.lang), indent=1, ensure_ascii=False))
    if a.roundtrip:
        lang = a.lang or detect_lang(a.roundtrip)
        tts = speak(a.roundtrip, lang, engine=a.engine)
        asr = transcribe(tts["path"], None)
        print(f"input     : {a.roundtrip}\n"
              f"tts       : {tts['engine']} {tts['voice']} first {tts['first_audio_ms']:.0f} ms "
              f"/ full {tts['ms']:.0f} ms ({tts['bytes']} bytes)\n"
              f"asr       : {asr['text']!r} [{asr['language']}] {asr['ms']:.0f} ms\n"
              f"match     : {a.roundtrip.strip().lower() == asr['text'].strip().lower()}")


if __name__ == "__main__":
    main()
