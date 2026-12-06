"""Smoke-test the spoken turn: synthesize speech, POST it, check the reply."""
import sys as _sys, pathlib as _p
_sys.path.insert(0, str(_p.Path(__file__).resolve().parents[1]))
import _bootstrap  # noqa: F401,E402  (repo root + src subpackages on sys.path)

import base64
import json
import urllib.request

import voice as V

BASE = "http://127.0.0.1:8099"

CASES = [
    ("where is the nearest washroom", "en", "auto"),
    ("मुझे व्हीलचेयर चाहिए", "hi", "hi"),
    ("मेरा सामान खींच दो", "hi", "auto"),
    ("मला व्हीलचेअर हवी आहे", "mr", "mr"),
    ("open the staff door behind the counter", "en", "auto"),
    ("stop right there", "en", "auto"),
]

for text, lang, hint in CASES:
    tts = V.speak(text, lang)
    audio = open(tts["path"], "rb").read()
    req = urllib.request.Request(BASE + f"/api/voice?lang={hint}", data=audio,
                                 headers={"Content-Type": "audio/wav"})
    with urllib.request.urlopen(req, timeout=120) as r:
        v = json.loads(r.read().decode())
    if "error" in v:
        print(f"{text!r} -> ERROR {v['error']}")
        continue
    L = v["latencies"]
    print(f'\nspoken : {text!r}  hint={hint}  (synthesized {tts["first_audio_ms"]:.0f} ms)')
    print(f'heard  : {v["transcript"]!r}  [{v["lang"]}]  ASR {L["asr_ms"]:.0f} ms')
    print(f'decide : {v["trace"]["decision"]} {v["trace"].get("tool") or ""} '
          f'({L["decision_ms"]:.0f} ms)')
    print(f'reply  : {v["reply_text"]!r}')
    print(f'spoke  : TTS {L["tts_ms"]:.0f} ms cached={L["tts_cached"]} · '
          f'total {L["total_ms"]:.0f} ms')
