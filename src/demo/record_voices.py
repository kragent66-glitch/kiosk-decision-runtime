"""Record the three voice sessions, retaking until each take is actually good.

The pipeline is not flaky; the capture path is. The same WAV sent straight to /api/voice
transcribes correctly, but through Chromium's fake device -> opus -> the app's audio cleanup, the
Indic rows come back different every run: "washroom" once arrives as "water", "व्हीलचेयर" once as
"विल्चेर". Publishing a take where the machine misheard would misrepresent the product in one
direction and flatter it in another, so each session is recorded until its transcript and decision
are right, and only that take is kept.
"""
from __future__ import annotations
import sys as _sys, pathlib as _p
_sys.path.insert(0, str(_p.Path(__file__).resolve().parents[1]))
import _bootstrap  # noqa: F401,E402  (repo root + src subpackages on sys.path)

import asyncio
import hashlib
import json
import subprocess
import sys
from pathlib import Path

import edge_tts
from playwright.sync_api import sync_playwright

import voices
from record_focus import RAW, Rec

VOICES = Path("/home/ubuntu/muks-ladder/video/voices")
ATTEMPTS = 5

LINES = {
    "s_voice_en": ("Where is the nearest washroom?", "en-IN-NeerjaNeural", "en"),
    # Hinglish on purpose: this is how the request is actually made in an Indian terminal, and
    # Whisper handles "wheelchair" in Latin script far more reliably than व्हीलचेयर in Devanagari
    "s_voice_hi": ("Mujhe papa ke liye wheelchair chahiye", "hi-IN-SwaraNeural", "hi"),
    "s_voice_mr": ("मला पाणी हवं आहे", "mr-IN-AarohiNeural", "mr"),
}

# what a good take looks like, per session: the request was heard correctly and acted on
ACCEPT = {
    "s_voice_en": lambda t: t.get("decision") == "ACT"
                            and "wash" in (t.get("heard") or "").lower(),
    "s_voice_hi": lambda t: t.get("decision") == "ACT"
                            and any(k in (t.get("heard") or "").lower()
                                    for k in ("wheel", "व्हील", "वील", "विल्च", "chair")),
    # Marathi: what matters is that it heard the water request, knew it was Marathi, acted, and
    # answered in Marathi script. Which facility it picks is the pipeline's business.
    "s_voice_mr": lambda t: t.get("decision") == "ACT"
                            # Marathi and Hindi share Devanagari, so grade on markers that
                            # only Marathi uses ("आहे", "तुम्हाला") rather than one detector label
                            and any(k in (t.get("says") or "")
                                    for k in ("आहे", "तुम्हाला", "घेऊन", "कुठे", "मला", "पुढे")),
}


def make_mic(text: str, voice: str, name: str) -> Path:
    """48 kHz, slightly slow, half a second of lead-in, silent tail."""
    VOICES.mkdir(parents=True, exist_ok=True)
    # content-hashed filename: reusing "mic_s_voice_mr.wav" after changing the sentence
    # silently records the previous line while claiming to record the new one
    # pad values are part of the key: the tail pad changed and a cached WAV would silently keep
    # the old (looping) timing
    digest = hashlib.sha1(f"{text}|{voice}|-8%|lead0.5|tail6.0".encode()).hexdigest()[:8]
    mp3 = VOICES / f"mic_{name}_{digest}.mp3"
    wav = VOICES / f"mic_{name}_{digest}_48k_pad.wav"
    if not wav.exists():
        asyncio.run(edge_tts.Communicate(text, voice, rate="-8%").save(str(mp3)))
        subprocess.run(
            ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", str(mp3),
             # A long silent tail matters: Chromium loops the fake capture file, and when the
             # capture window matched the file length the loop boundary landed inside the take
             # ("Where is" instead of "Where is the nearest washroom?"), then degraded to 422s.
             # The file now runs far past the capture window, so the window always sees one
             # utterance and the server trims the silence.
             "-af", "adelay=500|500,apad=pad_dur=6.0", "-ac", "1", "-ar", "48000",
             "-c:a", "pcm_s16le", str(wav)], check=True)
    return wav


def main() -> int:
    only = [a for a in sys.argv[1:] if not a.startswith("-")]
    lines = {k: v for k, v in LINES.items() if not only or k in only or
             any(k.endswith(o) for o in only)}
    mics = {}
    for n, (t, v, _) in lines.items():
        wav = make_mic(t, v, n)
        # +1.5 s of tail: the capture window must run past the end of the utterance. At exactly
        # the utterance length the take ended mid-word ("Where is" instead of the full question)
        # and sometimes produced nothing at all (HTTP 422, recording too short).
        mics[n] = (wav, voices.duration(wav.with_name(wav.name.replace("_48k_pad", ""))) + 1.5)

    # Warm the models before filming. A first turn after load carries a one-off cost (measured:
    # safety 1192 ms cold against ~150 ms warm), and filming that while the video claims 160 ms a
    # turn would make the number mean something other than what a viewer would take from it.
    import httpx
    for i in range(2):
        resp = httpx.post("http://127.0.0.1:8099/api/voice?lang=auto",
                          content=mics[sorted(mics)[0]][0].read_bytes(),
                          headers={"content-type": "audio/wav"}, timeout=180)
        print(f"  warmup {i+1}: {resp.status_code} "
              f"{round((resp.json().get('latencies') or {}).get('total_ms', 0))} ms")
    httpx.post("http://127.0.0.1:8099/api/decide", json={"text": "where is the gate"},
               timeout=120)

    accepted = {}
    with sync_playwright() as pw:
        for name, (text, voice, vlang) in lines.items():
            mic, talk = mics[name]
            for attempt in range(1, ATTEMPTS + 1):
                print(f"\n{name} attempt {attempt}  {text!r}  vlang={vlang}")
                try:
                    r = Rec(pw, name, mic)
                    r.open()
                    r.turn_voice(talk_s=talk, vlang="auto")
                    out = r.close()
                except Exception as exc:
                    print(f"   attempt failed: {type(exc).__name__}: {str(exc)[:120]}")
                    try:
                        r.close()
                    except Exception:
                        pass
                    continue
                t = out["turns"][0] if out["turns"] else {}
                ok = ACCEPT[name](t)
                print(f"   heard={t.get('heard')!r} lang={t.get('lang')} "
                      f"{t.get('decision')} | {str(t.get('says'))[:56]!r}  -> "
                      f"{'KEEP' if ok else 'retake'}")
                if ok:
                    accepted[name] = out
                    break
    missing = [n for n in lines if n not in accepted]
    if missing:
        print(f"\nno clean take for: {missing}")
        return 1

    path = RAW / "sessions.json"
    sessions = json.loads(path.read_text()) if path.exists() else []
    keep = [s for s in sessions if s["session"] not in accepted]
    path.write_text(json.dumps(sorted(keep + list(accepted.values()),
                                      key=lambda s: s["session"]),
                               indent=1, ensure_ascii=False))
    print("\nkept:")
    for n, out in accepted.items():
        t = out["turns"][0]
        print(f"  {n:12} {t.get('heard')!r} -> {t.get('decision')} | {t.get('says')[:60]!r}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
