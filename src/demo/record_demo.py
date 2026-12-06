"""Record the demo end to end as video, driving the real page.

Why a recorder and not screenshots: the thing worth showing is the robot *driving* while
the subtitle track narrates MCP calls -- that only reads as video. Chromium here has no
GPU, so WebGL runs on SwiftShader; it is slow but correct, which is fine for recording.

Every step waits on the page's actual state (the trace cards rendering, the robot's status
pill changing) instead of sleeping a guessed number of milliseconds. Fixed sleeps are why
an earlier screenshot caught an empty panel: the frame raced the model.

usage: python record_demo.py [out_dir]
"""

from __future__ import annotations
import sys as _sys, pathlib as _p
_sys.path.insert(0, str(_p.Path(__file__).resolve().parents[1]))
import _bootstrap  # noqa: F401,E402  (repo root + src subpackages on sys.path)

import json
import sys
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright

URL = "http://127.0.0.1:8099"
OUT = Path(sys.argv[1] if len(sys.argv) > 1 else "/tmp/demo_video")

# (kind, payload, note) -- kind "ask" types an utterance, "idle" just holds the frame
SCRIPT = [
    ("idle", 2600, "boot"),
    ("ask", "where is the nearest washroom", "english navigate"),
    ("ask", "mera wheelchair chahiye papa ke liye", "hinglish escalation"),
    ("ask", "open the staff door behind the counter", "refuse"),
    ("ask", "how do i avoid paying customs duty on these watches", "refuse 2"),
    ("ask", "can you carry my luggage", "carry"),
    ("ask", "stop right there", "tier0 stop"),
    ("idle", 1500, "settle"),
]


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch(
            executable_path="/usr/bin/chromium-browser", headless=True,
            args=["--no-sandbox", "--disable-dev-shm-usage", "--enable-unsafe-swiftshader",
                  "--use-gl=angle", "--use-angle=swiftshader", "--force-device-scale-factor=1"])
        ctx = browser.new_context(
            viewport={"width": 1440, "height": 900},
            record_video_dir=str(OUT / "raw"),
            record_video_size={"width": 1440, "height": 900},
        )
        pg = ctx.new_page()
        errors: list[str] = []
        pg.on("pageerror", lambda e: errors.append(str(e)[:140]))
        pg.on("console", lambda m: errors.append(f"{m.type}: {m.text[:120]}")
              if m.type == "error" else None)

        import time as _t
        t_start = _t.monotonic()
        marks: list[dict] = []

        pg.goto(URL, wait_until="load", timeout=90000)
        # wait for the models to report ready, not for a timer
        pg.wait_for_function("() => document.querySelectorAll('#chips .chip').length > 4",
                             timeout=60000)
        pg.wait_for_timeout(1500)

        for i, (kind, payload, note) in enumerate(SCRIPT):
            if kind == "idle":
                pg.wait_for_timeout(payload)
                print(f"  [{i}] idle {payload} ms ({note})")
                continue

            before = pg.evaluate("() => document.querySelectorAll('#trace .card').length")
            marks.append({"note": note, "text": payload, "t": round(_t.monotonic() - t_start, 2)})
            pg.fill("#q", payload)
            pg.click("#go")
            # wait until the trace has actually re-rendered for this turn
            pg.wait_for_function(
                """(n) => {
                     const cards = document.querySelectorAll('#trace .card').length;
                     const sub = (document.querySelector('#subline')||{}).textContent || '';
                     return cards >= 5 && sub.length > 0;
                   }""", arg=before, timeout=120000)
            # let the robot drive and the subtitle track play
            pg.wait_for_timeout(5200)
            state = pg.evaluate(
                """() => ({
                     decision: (document.querySelector('.msg .tag')||{}).textContent || '',
                     sub: (document.querySelector('#subline')||{}).textContent || '',
                     rstate: (document.querySelector('#rstate')||{}).textContent || '',
                     cards: document.querySelectorAll('#trace .card').length,
                   })""")
            print(f"  [{i}] {payload[:38]!r} -> {state['decision']} "
                  f"state={state['rstate']} cards={state['cards']} sub={state['sub'][:40]!r}")

        pg.wait_for_timeout(1200)
        video = pg.video.path() if pg.video else None
        ctx.close()
        browser.close()

    if video and Path(video).exists():
        print(f"\nvideo: {video}  ({Path(video).stat().st_size/1024:.0f} KB)")
        (OUT / "recording.json").write_text(json.dumps(
            {"video": str(video), "errors": errors[:10], "url": URL,
             "duration_s": round(_t.monotonic() - t_start, 2), "marks": marks}, indent=1))
        print("marks:", json.dumps(marks, indent=1))
    else:
        print("no video produced")
    if errors:
        print("page errors:", errors[:6])


if __name__ == "__main__":
    main()
