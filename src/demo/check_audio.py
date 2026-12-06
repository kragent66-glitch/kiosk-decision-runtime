"""Prove the robot's reply audio is real: decode it, measure duration and loudness.

The endpoint returns base64 WAV, so this parses the header, computes RMS to confirm
the clip is not silence, and reports which voice per language. It cannot prove the
browser plays it (no browser on this box) -- only that the audio handed to the page
is genuine speech.
"""
import sys as _sys, pathlib as _p
_sys.path.insert(0, str(_p.Path(__file__).resolve().parents[1]))
import _bootstrap  # noqa: F401,E402  (repo root + src subpackages on sys.path)

import base64
import io
import json
import struct
import urllib.request
import wave

import numpy as np

import voice as V

BASE = "http://127.0.0.1:8099"

CASES = [
    ("where is the nearest washroom", "en", "auto"),
    ("मुझे व्हीलचेयर चाहिए", "hi", "hi"),
    ("मला व्हीलचेअर हवी आहे", "mr", "mr"),
    ("open the staff door behind the counter", "en", "auto"),
]


def wav_stats(data: bytes) -> dict:
    with wave.open(io.BytesIO(data), "rb") as wf:
        n, sr, ch = wf.getnframes(), wf.getframerate(), wf.getnchannels()
        raw = wf.readframes(n)
    samples = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    rms = float(np.sqrt(np.mean(samples ** 2))) if len(samples) else 0.0
    peak = float(np.max(np.abs(samples))) if len(samples) else 0.0
    return {"seconds": round(n / sr, 2), "sample_rate": sr, "channels": ch,
            "rms": round(rms, 4), "peak": round(peak, 3),
            "silent": bool(peak < 0.01)}


for text, lang, hint in CASES:
    tts = V.speak(text, lang)                       # what the passenger said
    audio = open(tts["path"], "rb").read()
    req = urllib.request.Request(BASE + f"/api/voice?lang={hint}", data=audio,
                                 headers={"Content-Type": "audio/wav"})
    with urllib.request.urlopen(req, timeout=120) as r:
        v = json.loads(r.read().decode())
    if "error" in v:
        print(f"{text!r} -> ERROR {v['error']}")
        continue

    reply_audio = base64.b64decode(v["audio_b64"])
    is_wav = reply_audio[:4] == b"RIFF"
    stats = wav_stats(reply_audio) if is_wav else {}
    print(f'\npassenger said : {text!r}')
    print(f'robot heard    : {v["transcript"]!r}  ({v["lang"]})')
    print(f'robot says     : {v["reply_text"]!r}')
    print(f'audio returned : {len(reply_audio)} bytes, mime {v["audio_mime"]}, '
          f'wav header {is_wav}')
    if stats:
        print(f'                 {stats["seconds"]}s @ {stats["sample_rate"]} Hz, '
              f'RMS {stats["rms"]}, peak {stats["peak"]}, '
              f'silent={stats["silent"]}')
    print(f'spoken by      : {v["engines"]["tts"]} · voice {v["latencies"].get("tts_cached") and "cached" or ""}')
