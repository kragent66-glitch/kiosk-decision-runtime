"""Drive a real spoken turn in a headless browser using a fake microphone.

Chromium can be handed a WAV file as its microphone. That means the demo video can show the
genuine path (browser capture, upload, ASR, decision, TTS) rather than a text box pretending
to be a voice UI. This proves the path works before anything is recorded, and it fails loudly
if the transcript does not match what was spoken.
"""
from __future__ import annotations
import sys as _sys, pathlib as _p
_sys.path.insert(0, str(_p.Path(__file__).resolve().parents[1]))
import _bootstrap  # noqa: F401,E402  (repo root + src subpackages on sys.path)

import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

URL = "http://127.0.0.1:8099"
VOICE = Path("/home/ubuntu/muks-ladder/video/voices")


def run(wav: Path, expect: str, hold_s: float = 3.6) -> dict:
    with sync_playwright() as p:
        b = p.chromium.launch(
            executable_path="/usr/bin/chromium-browser", headless=True,
            args=[
                "--no-sandbox", "--enable-unsafe-swiftshader", "--use-gl=swiftshader",
                "--use-fake-ui-for-media-stream",
                "--use-fake-device-for-media-stream",
                f"--use-file-for-fake-audio-capture={wav}",
                "--autoplay-policy=no-user-gesture-required",
            ])
        pg = b.new_page(viewport={"width": 1440, "height": 950})
        pg.goto(URL, wait_until="load", timeout=90000)
        pg.wait_for_timeout(3500)
        pg.click("#mic")
        pg.wait_for_timeout(int(hold_s * 1000))
        pg.click("#mic")                       # stop -> uploads -> decides -> speaks
        try:
            pg.wait_for_function(
                'document.querySelector("#replybar").style.display==="block"', timeout=60000)
        except Exception:
            status = pg.eval_on_selector("#vstatus", "e => e.textContent")
            b.close()
            return {"ok": False, "error": f"no spoken turn rendered; status={status!r}"}
        data = pg.evaluate("""() => {
            const bar = document.querySelector('#replybar');
            const rows = [...bar.querySelectorAll('.row')].map(r => r.textContent.trim());
            return {
              transcript: rows.find(t => t.startsWith('heard')) || '',
              says: rows.find(t => t.startsWith('says')) || '',
              lang: rows.find(t => t.startsWith('lang')) || '',
              chips: [...bar.querySelectorAll('.chip')].map(c => c.textContent.trim()),
              decision: document.querySelector('#vdecision').textContent,
              headline: document.querySelector('#verdict').textContent,
              state: document.querySelector('#rstate').textContent,
              subtitle: document.querySelector('#subline').textContent,
            };
        }""")
        b.close()
    got = data["transcript"].replace("heard", "").strip().lower()
    ok = expect.lower() in got
    return {"ok": ok, "expect": expect, "got": got, **data}


if __name__ == "__main__":
    cases = [
        (VOICE / "user_washroom_16k.wav", "where is the nearest washroom"),
        (VOICE / "user_wheelchair_16k.wav", "wheelchair"),
    ]
    bad = 0
    for wav, expect in cases:
        if not wav.exists():
            print(f"MISSING {wav}")
            bad += 1
            continue
        r = run(wav, expect)
        flag = "PASS" if r["ok"] else "FAIL"
        print(f"[{flag}] {wav.name}")
        print(f"    heard   : {r.get('got')!r}")
        print(f"    says    : {r.get('says')!r}")
        print(f"    decision: {r.get('decision')} | headline: {r.get('headline')!r}")
        print(f"    state   : {r.get('state')} | subtitle: {r.get('subtitle')!r}")
        print(f"    chips   : {r.get('chips')}")
        if not r["ok"]:
            bad += 1
            print(f"    error   : {r.get('error')}")
    print("\nVOICE UI:", "all spoken turns worked" if not bad else f"{bad} case(s) failed")
    sys.exit(1 if bad else 0)
