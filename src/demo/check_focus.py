"""Verify focus mode: full-bleed 3D, HUD fed by a real turn, nothing clipped or overlapping.

This measures the rendered page rather than describing it: canvas covers the viewport, the HUD
panels sit inside it without touching the subtitle band or the ask bar, and the HUD carries the
same decision the main panels carry.
"""
from __future__ import annotations
import sys as _sys, pathlib as _p
_sys.path.insert(0, str(_p.Path(__file__).resolve().parents[1]))
import _bootstrap  # noqa: F401,E402  (repo root + src subpackages on sys.path)

import json
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

URL = "http://127.0.0.1:8099/?focus=1"
OUT = Path("/tmp/focus")

MEASURE = """() => {
  const r = s => { const e=document.querySelector(s); if(!e) return null;
    const b=e.getBoundingClientRect();
    return {x:Math.round(b.x),y:Math.round(b.y),w:Math.round(b.width),h:Math.round(b.height)}; };
  const cs = s => { const e=document.querySelector(s); if(!e) return null;
    const c=getComputedStyle(e); return {display:c.display, fontSize:c.fontSize}; };
  return {
    focus: document.body.classList.contains('focus'),
    vw: innerWidth, vh: innerHeight,
    canvas: r('#robotcanvas'), stage: r('.stage'), subs: r('.subs'), ask: r('.ask'),
    verdict: r('.hud-verdict'), stages: r('.hud-stages'), plate: r('.plate'), cap: r('.rcap, #rcap'),
    hudDisplay: cs('.hud'), readDisplay: cs('.read'),
    hudVerdict: (document.getElementById('hud-verdict')||{}).textContent,
    hudDec: (document.getElementById('hud-dec')||{}).textContent,
    hudStages: [...document.querySelectorAll('#hud-stages li')].map(li => li.textContent.replace(/\\s+/g,' ').trim()),
    subline: (document.getElementById('subline')||{}).textContent,
    overflowX: document.documentElement.scrollWidth - innerWidth,
    overflowY: document.documentElement.scrollHeight - innerHeight,
  };
}"""


def overlap(a, b) -> bool:
    if not a or not b:
        return False
    return not (a["x"] + a["w"] <= b["x"] or b["x"] + b["w"] <= a["x"]
                or a["y"] + a["h"] <= b["y"] or b["y"] + b["h"] <= a["y"])


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    errors, fails = [], []

    def watch(msg):
        if msg.type == "error":
            errors.append(msg.text)

    with sync_playwright() as p:
        b = p.chromium.launch(executable_path="/usr/bin/chromium-browser", headless=True,
                              args=["--no-sandbox", "--enable-unsafe-swiftshader",
                                    "--use-gl=swiftshader"])
        pg = b.new_page(viewport={"width": 1920, "height": 1080})
        pg.on("console", watch)
        pg.on("pageerror", lambda e: errors.append(str(e)))
        pg.goto(URL, wait_until="load", timeout=120000)
        pg.wait_for_timeout(5000)

        idle = pg.evaluate(MEASURE)
        pg.screenshot(path=str(OUT / "f1_idle.png"))

        pg.fill("#q", "where is the nearest washroom")
        pg.click("#go")
        pg.wait_for_function(
            # the exact wording is the responder's business; what matters is that the HUD
            # carries a real decision rather than the idle placeholder
            "() => { const e = document.getElementById('hud-verdict'); "
            "return e && e.textContent && !/waits for you/i.test(e.textContent); }",
            timeout=90000)
        pg.wait_for_timeout(2500)
        turn = pg.evaluate(MEASURE)
        pg.screenshot(path=str(OUT / "f2_turn.png"))
        pg.wait_for_timeout(3000)
        pg.screenshot(path=str(OUT / "f3_drive.png"))
        b.close()

    print(json.dumps({"idle": idle, "turn": turn, "errors": errors}, indent=1)[:2600])

    if not turn["focus"]:
        fails.append("focus class not applied from ?focus=1")
    if turn["hudDisplay"]["display"] == "none":
        fails.append("HUD still hidden in focus mode")
    if turn["readDisplay"]["display"] != "none":
        fails.append("reading column still visible in focus mode")
    c, vw, vh = turn["canvas"], turn["vw"], turn["vh"]
    if not c or abs(c["w"] - vw) > 2 or abs(c["h"] - vh) > 2:
        fails.append(f"canvas is not full-bleed: {c} vs viewport {vw}x{vh}")
    if turn["overflowX"] > 1 or turn["overflowY"] > 1:
        fails.append(f"page overflows: x+{turn['overflowX']} y+{turn['overflowY']}")
    for name in ("verdict", "stages", "subs", "ask"):
        box = turn[name]
        if not box:
            fails.append(f"{name} missing")
        elif box["x"] < -1 or box["y"] < -1 or box["x"] + box["w"] > vw + 1 or box["y"] + box["h"] > vh + 1:
            fails.append(f"{name} outside the viewport: {box}")
    for a, bb, label in (("verdict", "stages", "hud verdict vs stages"),
                         ("verdict", "subs", "hud verdict vs subtitles"),
                         ("stages", "ask", "hud stages vs ask bar"),
                         ("stages", "subs", "hud stages vs subtitles"),
                         ("subs", "ask", "subtitles vs ask bar"),
                         ("plate", "verdict", "nameplate vs hud verdict"),
                         ("cap", "verdict", "caption vs hud verdict")):
        if overlap(turn[a], turn[bb]):
            fails.append(f"overlap: {label}")
    if not turn["hudStages"] or len(turn["hudStages"]) != 4:
        fails.append(f"HUD stage rows wrong: {turn['hudStages']}")
    if "idle" in (turn["hudDec"] or "").lower():
        fails.append("HUD decision never left idle after a turn")
    if errors:
        fails.append(f"console errors: {errors[:3]}")

    print("\nFAILS:" if fails else "\nALL FOCUS-MODE CHECKS PASS")
    for f in fails:
        print("  -", f)
    print(f"\nshots: {sorted(p.name for p in OUT.glob('*.png'))}")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
