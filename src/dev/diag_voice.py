"""Time exactly how long the browser's spoken turn takes to come back, and what it returns.

Every retake was timing out at 240 s while the server logged 200 OK, so the question is not
whether the turn works but when it finishes and what the page does with it.
"""
from __future__ import annotations
import sys as _sys, pathlib as _p
_sys.path.insert(0, str(_p.Path(__file__).resolve().parents[1]))
import _bootstrap  # noqa: F401,E402  (repo root + src subpackages on sys.path)

import glob
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

MIC = sorted(glob.glob("/home/ubuntu/muks-ladder/video/voices/mic_s_voice_mr*_48k_pad.wav"))[-1]
CHROME = "/usr/bin/chromium-browser"


def main() -> None:
    with sync_playwright() as pw:
        ctx = pw.chromium.launch_persistent_context(
            user_data_dir="/tmp/mrdiag3/profile", executable_path=CHROME, headless=True,
            args=["--no-sandbox", "--enable-unsafe-swiftshader", "--use-gl=swiftshader",
                  "--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream",
                  f"--use-file-for-fake-audio-capture={Path(MIC).resolve()}",
                  "--autoplay-policy=no-user-gesture-required"],
            viewport={"width": 1600, "height": 900})
        pg = ctx.pages[0] if ctx.pages else ctx.new_page()
        seen = {}
        pg.on("response", lambda r: seen.setdefault("resp", (r.status, round(time.time() - t0, 1)))
              if "/api/voice" in r.url else None)
        pg.goto("http://127.0.0.1:8099/?focus=1", wait_until="load", timeout=120000)
        pg.wait_for_function("() => document.querySelectorAll('#hud-stages li').length === 4",
                             timeout=120000)

        pg.evaluate("document.getElementById('mic').click()")
        pg.wait_for_timeout(400)
        print("mic label while recording:", pg.inner_text("#mic"))
        pg.wait_for_timeout(3000)
        t0 = time.time()
        pg.evaluate("document.getElementById('mic').click()")
        print("stopped; waiting for the response...")

        for i in range(40):
            pg.wait_for_timeout(5000)
            if "resp" in seen:
                print("RESPONSE", seen["resp"])
                break
            if i % 2 == 0:
                v = pg.inner_text("#hud-verdict")[:44]
                st = pg.inner_text("#vstatus")[:60]
                print(f"  t+{(i+1)*5}s verdict={v!r} status={st!r} mic={pg.inner_text('#mic')!r}")
        print("timings:", seen)
        print("verdict now:", pg.inner_text("#hud-verdict"),
              "| says:", pg.inner_text("#subline")[:70])
        ctx.close()


if __name__ == "__main__":
    main()
