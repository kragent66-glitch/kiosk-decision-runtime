"""Run the recorder's own voice-turn path once, with the page state printed every second.

The retake loop fails at "wait for #subline.say" while a hand-driven turn works, so the difference
is inside Rec. This drives exactly that code and shows what the subtitle element is doing.
"""
from __future__ import annotations
import sys as _sys, pathlib as _p
_sys.path.insert(0, str(_p.Path(__file__).resolve().parents[1]))
import _bootstrap  # noqa: F401,E402  (repo root + src subpackages on sys.path)

import sys
import time
from pathlib import Path

sys.path.insert(0, "/home/ubuntu/muks-ladder")

from playwright.sync_api import sync_playwright

import record_focus

MIC = Path("/home/ubuntu/muks-ladder/video/voices/mic_s_voice_mr_48k_pad.wav")

with sync_playwright() as pw:
    r = record_focus.Rec(pw, "diag_probe", MIC)
    r.open()
    r.pg.on("pageerror", lambda e: print("PAGEERROR", str(e)[:160]))
    r.pg.on("response", lambda x: "/api/voice" in x.url and print("RESP", x.status, x.url))

    # replicate turn_voice step by step so the failure point is obvious
    try:
        r.pg.select_option("#vlang", "auto")
    except Exception as exc:
        print("select_option failed:", exc)
    r.pg.click("#mic")
    r.pg.wait_for_function("() => document.getElementById('mic').classList.contains('rec')",
                           timeout=20000)
    print("capture started")
    r.pg.wait_for_timeout(3200)
    with r.pg.expect_request(lambda q: "/api/voice" in q.url, timeout=30000) as info:
        r.pg.click("#mic")
    req = info.value
    t0 = time.monotonic()
    resp = req.response()
    while resp is None and time.monotonic() - t0 < 150:
        r.pg.wait_for_timeout(400)
        resp = req.response()
    print(f"response after {time.monotonic() - t0:.1f}s ->", resp.status if resp else None)
    if resp:
        body = resp.json()
        print("beats:", [b.get("kind") for b in (body.get("beats") or [])])
    for i in range(25):
        r.pg.wait_for_timeout(1000)
        st = r.pg.evaluate("""() => {
            const e = document.getElementById('subline');
            if (!e) return {missing: true};
            const cs = getComputedStyle(e), box = e.getBoundingClientRect();
            return {cls: e.className, text: (e.textContent || '').slice(0, 40),
                    display: cs.display, visibility: cs.visibility, opacity: cs.opacity,
                    w: Math.round(box.width), h: Math.round(box.height)};
        }""")
        print(i + 1, st)
        if "say" in str(st.get("cls")):
            break
    r.close()
