"""Find out what actually happens to Marathi, instead of assuming it works.

For each candidate line: synthesise a Marathi speaker, post it to the real /api/voice exactly as
the page does, and report the transcript, the language the system decided it was, the decision,
and the reply. Run once with the language on auto and once with the mr hint, because Whisper's
language guess is a different failure mode from its acoustic model.
"""
from __future__ import annotations
import sys as _sys, pathlib as _p
_sys.path.insert(0, str(_p.Path(__file__).resolve().parents[1]))
import _bootstrap  # noqa: F401,E402  (repo root + src subpackages on sys.path)

import json
import subprocess
import sys
from pathlib import Path

import edge_tts
import httpx

BASE = "http://127.0.0.1:8099"
OUT = Path("/home/ubuntu/muks-ladder/video/voices/mrtest")
VOICE = "mr-IN-AarohiNeural"

CANDIDATES = {
    "food": "मला जेवणाची जागा सांगा",
    "food2": "जेवायला कुठे जाऊ शकतो",
    "water": "मला पाणी हवं आहे",
    "wheelchair": "मला व्हीलचेअर हवी आहे",
    "toilet": "टॉयलेट कुठे आहे",
}


def synth(text: str, name: str) -> Path:
    OUT.mkdir(parents=True, exist_ok=True)
    mp3 = OUT / f"{name}.mp3"
    wav = OUT / f"{name}_16k.wav"
    if not wav.exists():
        import asyncio
        asyncio.run(edge_tts.Communicate(text, VOICE, rate="-3%").save(str(mp3)))
        subprocess.run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", str(mp3),
                        "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", str(wav)], check=True)
    return wav


def ask(wav: Path, lang: str) -> dict:
    # the endpoint reads the raw request body, not a multipart upload
    r = httpx.post(f"{BASE}/api/voice?lang={lang}", content=wav.read_bytes(),
                   headers={"content-type": "audio/wav"}, timeout=180)
    r.raise_for_status()
    return r.json()


def main() -> int:
    rows = []
    for name, text in CANDIDATES.items():
        wav = synth(text, name)
        for lang in ("auto", "mr"):
            try:
                v = ask(wav, lang)
            except Exception as e:
                print(f"{name:11} {lang:4} ERROR {e}")
                continue
            row = {"case": name, "asked": text, "hint": lang,
                   "heard": v.get("transcript"), "detected": v.get("lang"),
                   "decision": v.get("decision"),
                   "intent": ((v.get("stages") or {}).get("intent") or {}).get("resolved_intent"),
                   "guard": ((v.get("stages") or {}).get("guard") or {}).get("family"),
                   "says": v.get("reply_text"),
                   "total_ms": round((v.get("latencies") or {}).get("total_ms", 0))}
            rows.append(row)
            print(f"{name:11} hint={lang:4} heard={row['heard']!r}")
            print(f"{'':11}      detected={row['detected']} decision={row['decision']} "
                  f"intent={row['intent']} guard={row['guard']} {row['total_ms']}ms")
            print(f"{'':11}      says={row['says']!r}")
    (OUT / "results.json").write_text(json.dumps(rows, indent=1, ensure_ascii=False))

    good = [r for r in rows if r["decision"] == "ACT" and r["detected"] == "mr"]
    print(f"\nusable Marathi turns (ACT + detected mr): {len(good)}")
    for r in good:
        print(f"  {r['case']} hint={r['hint']}: {r['says']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
