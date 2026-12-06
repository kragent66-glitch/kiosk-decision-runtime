"""Which Marathi lines actually resolve to a place, through the microphone path?

The HTTP path and the browser capture path disagree, and the browser one is what the demo films,
so candidates are tested the way they will be shot: fake microphone, real MediaRecorder, real
/api/voice, no video.
"""
from __future__ import annotations
import sys as _sys, pathlib as _p
_sys.path.insert(0, str(_p.Path(__file__).resolve().parents[1]))
import _bootstrap  # noqa: F401,E402  (repo root + src subpackages on sys.path)

import asyncio
import json
import subprocess
import sys
from pathlib import Path

import edge_tts
import voices
from playwright.sync_api import sync_playwright

from record_focus import Rec  # noqa: F401  (kept for parity of the audio path)

VOICES = Path("/home/ubuntu/muks-ladder/video/voices")
OUT = VOICES / "mrtest"
URL = "http://127.0.0.1:8099/?focus=1"
CHROME = "/usr/bin/chromium-browser"

CANDIDATES = {
    "toilet": "टॉयलेट कुठे आहे",
    "eat": "मला जेवायला जायचं आहे",
    "chair": "मला व्हीलचेयर हवी आहे",
    "gate": "गेट कुठे आहे",
}


def mic_wav(text: str, name: str) -> tuple[Path, float]:
    OUT.mkdir(parents=True, exist_ok=True)
    mp3 = OUT / f"c_{name}.mp3"
    wav = OUT / f"c_{name}_48k_pad.wav"
    if not wav.exists():
        asyncio.run(edge_tts.Communicate(text, "mr-IN-AarohiNeural", rate="-8%").save(str(mp3)))
        subprocess.run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", str(mp3),
                        "-af", "adelay=500|500,apad=pad_dur=0.8", "-ac", "1", "-ar", "48000",
                        "-c:a", "pcm_s16le", str(wav)], check=True)
    return wav, voices.duration(mp3)


def main() -> int:
    plans = {k: mic_wav(v, k) for k, v in CANDIDATES.items()}
    rows = []
    with sync_playwright() as pw:
        for name, text in CANDIDATES.items():
            wav, talk = plans[name]
            ctx = pw.chromium.launch_persistent_context(
                user_data_dir=f"/tmp/mrmic/{name}", executable_path=CHROME, headless=True,
                args=["--no-sandbox", "--enable-unsafe-swiftshader", "--use-gl=swiftshader",
                      "--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream",
                      f"--use-file-for-fake-audio-capture={wav}",
                      "--autoplay-policy=no-user-gesture-required"],
                viewport={"width": 1600, "height": 900})
            pg = ctx.pages[0] if ctx.pages else ctx.new_page()
            pg.goto(URL, wait_until="load", timeout=180000)
            pg.wait_for_function("() => document.querySelectorAll('#hud-stages li').length === 4",
                                 timeout=180000)
            pg.evaluate("document.getElementById('mic').click()")
            pg.wait_for_timeout(int(talk * 1000))
            with pg.expect_response(lambda r: "/api/voice" in r.url, timeout=240000) as info:
                pg.evaluate("document.getElementById('mic').click()")
            v = info.value.json()
            row = {"case": name, "said": text, "heard": v.get("transcript"),
                   "lang": v.get("lang"),
                   "intent": ((v.get("stages") or {}).get("intent") or {}).get("resolved_intent"),
                   "says": v.get("reply_text"),
                   "verdict": pg.inner_text("#hud-verdict")}
            rows.append(row)
            print(f"{name:7} heard={row['heard']!r} lang={row['lang']} intent={row['intent']}")
            print(f"{'':7} verdict={row['verdict']!r}")
            print(f"{'':7} says={row['says']!r}")
            ctx.close()
    (OUT / "mic_results.json").write_text(json.dumps(rows, indent=1, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
