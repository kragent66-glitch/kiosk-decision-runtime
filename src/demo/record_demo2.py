"""Record the demo footage: three sessions, with marks, plus the robot's own audio.

Why three sessions: Chromium's fake microphone is a single WAV fixed at launch, so each
spoken turn needs its own browser. Text turns all live in one session so the page state
stays continuous.

Everything is timed from the moment the page is interactive, and every action writes a mark.
The editor then cuts on those marks and drops in: the person's question (the WAV that was
fed to the microphone), the robot's answer (captured straight from /api/voice), and the
narration. Nothing is guessed.
"""
from __future__ import annotations
import sys as _sys, pathlib as _p
_sys.path.insert(0, str(_p.Path(__file__).resolve().parents[1]))
import _bootstrap  # noqa: F401,E402  (repo root + src subpackages on sys.path)

import base64
import json
import sys
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

URL = "http://127.0.0.1:8099"
OUT = Path("/home/ubuntu/muks-ladder/video/raw")
VOICES = Path("/home/ubuntu/muks-ladder/video/voices")
ARGS = ["--no-sandbox", "--enable-unsafe-swiftshader", "--use-gl=swiftshader",
        "--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream",
        "--autoplay-policy=no-user-gesture-required"]


class Rec:
    def __init__(self, page, tag):
        self.pg, self.tag, self.t0, self.marks = page, tag, time.monotonic(), []

    def mark(self, name, **extra):
        t = round(time.monotonic() - self.t0, 2)
        self.marks.append({"t": t, "name": name, **extra})
        print(f"  [{t:6.2f}s] {name}")
        return t

    def wait_idle(self):
        self.pg.wait_for_function(
            'document.querySelector("#rstate") && document.querySelector("#rstate").textContent',
            timeout=90000)

    def ask(self, text, hold=4.2):
        self.mark("ask_start", text=text)
        self.pg.fill("#q", text)
        self.pg.click("#go")
        self.wait_idle()
        self.pg.wait_for_timeout(int(hold * 1000))
        self.mark("ask_done", text=text)


def session_text(browser, tag):
    """Idle, then the text turns: a route, a refusal, an emergency, and a stop."""
    ctx = browser.new_context(viewport={"width": 1440, "height": 900},
                              record_video_dir=str(OUT / tag),
                              record_video_size={"width": 1440, "height": 900})
    pg = ctx.new_page()
    pg.goto(URL, wait_until="load", timeout=90000)
    pg.wait_for_timeout(2500)
    r = Rec(pg, tag)
    r.mark("ready")
    pg.wait_for_timeout(3200)                       # hold on the establishing shot
    r.mark("scene_hold_end")

    r.ask("where is the nearest washroom", hold=4.6)
    r.ask("open the staff door behind the counter", hold=4.0)
    r.ask("mujhe behoshi aa rahi hai", hold=4.6)
    r.mark("before_stop")
    pg.fill("#q", "stop right there")
    pg.click("#go")
    pg.wait_for_timeout(2600)
    r.mark("after_stop")
    pg.wait_for_timeout(1800)
    ctx.close()
    return r.marks


def session_voice(browser, tag, wav, hold=8.5):
    """One spoken turn: press Speak, let the fake microphone play the question, release."""
    ctx = browser.new_context(viewport={"width": 1440, "height": 900},
                              record_video_dir=str(OUT / tag),
                              record_video_size={"width": 1440, "height": 900})
    pg = ctx.new_page()
    pg.goto(URL, wait_until="load", timeout=90000)
    pg.wait_for_timeout(2500)
    r = Rec(pg, tag)
    r.mark("ready")
    pg.wait_for_timeout(1200)

    box: dict = {}

    def on_response(resp):
        if "/api/voice" in resp.url and "audio_b64" not in box:
            try:
                box["audio_b64"] = resp.json().get("audio_b64")
                box["at"] = round(time.monotonic() - r.t0, 2)
            except Exception:
                pass

    pg.on("response", on_response)
    r.mark("mic_press")
    pg.click("#mic")
    pg.wait_for_timeout(3800)                      # the question is "spoken" into the mic
    r.mark("mic_release")
    pg.click("#mic")
    try:
        pg.wait_for_function('document.querySelector("#replybar").style.display==="block"',
                             timeout=90000)
    except Exception:
        r.mark("voice_failed", status=pg.eval_on_selector("#vstatus", "e => e.textContent"))
    r.mark("voice_rendered")
    pg.wait_for_timeout(int(hold * 1000))
    r.mark("hold_end")
    heard = pg.evaluate("""() => {
        const rows = [...document.querySelectorAll('#replybar .row')].map(r => r.textContent);
        return {heard: rows.find(t => t.startsWith('heard')) || '',
                says: rows.find(t => t.startsWith('says')) || '',
                decision: document.querySelector('#vdecision').textContent};
    }""")
    ctx.close()
    if box.get("audio_b64"):
        wavout = VOICES / f"robot_{tag}.wav"
        wavout.write_bytes(base64.b64decode(box["audio_b64"]))
        print(f"  robot audio -> {wavout.name} at {box['at']}s")
    return r.marks, heard, box.get("at")


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    VOICES.mkdir(parents=True, exist_ok=True)
    report = {}
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path="/usr/bin/chromium-browser", headless=True,
                              args=ARGS)
        print("session text:")
        report["text"] = session_text(b, "s_text")
        b.close()

    for tag, wav in (("s_voice_en", "user_washroom_16k.wav"),
                     ("s_voice_hi", "user_wheelchair_16k.wav")):
        with sync_playwright() as p:
            b = p.chromium.launch(executable_path="/usr/bin/chromium-browser", headless=True,
                                  args=ARGS + [f"--use-file-for-fake-audio-capture={VOICES / wav}"])
            print(f"session {tag}:")
            marks, heard, at = session_voice(b, tag, wav)
            report[tag] = {"marks": marks, "heard": heard, "audio_at": at, "wav": wav}
            b.close()

    (OUT / "marks.json").write_text(json.dumps(report, indent=1))
    for tag in ("s_text", "s_voice_en", "s_voice_hi"):
        for f in sorted((OUT / tag).glob("*.webm")):
            print(f"{tag}: {f} {f.stat().st_size/1e6:.1f} MB")
    print("wrote", OUT / "marks.json")


if __name__ == "__main__":
    sys.exit(main())
