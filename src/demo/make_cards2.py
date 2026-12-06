"""Render the 1080p card set in the app's own typography.

Cards are laid out in the browser so they use the same fonts as the product (Instrument Serif,
Inter, JetBrains Mono). Rendered at 2x and halved at overlay time, so the type stays crisp.

Placement is decided by what focus mode leaves empty: the wordmark owns the top left, the trace
rail owns the top right, and the subtitle band owns the bottom. That leaves a chyron slot across
the top centre, which is where every beat card goes.
"""
from __future__ import annotations
import sys as _sys, pathlib as _p
_sys.path.insert(0, str(_p.Path(__file__).resolve().parents[1]))
import _bootstrap  # noqa: F401,E402  (repo root + src subpackages on sys.path)

import json
from pathlib import Path

from playwright.sync_api import sync_playwright

OUT = Path("/home/ubuntu/muks-ladder/video/cards2")
W, H = 760, 122

FONTS = """@import url('https://fonts.googleapis.com/css2?family=Instrument+Serif:ital@0;1&family=Inter:wght@400;500;600&family=JetBrains+Mono:wght@400;500&display=swap');"""

BASE = """
*{box-sizing:border-box}
body{margin:0;background:transparent;font-family:Inter,sans-serif;color:#f2efe7}
.card{width:%dpx;height:%dpx;display:flex;align-items:center;gap:16px;padding:16px 22px;
  background:rgba(9,8,7,.90);border:1px solid rgba(227,179,65,.30);border-radius:18px}
.bar{width:6px;align-self:stretch;border-radius:4px;background:linear-gradient(180deg,#e3b341,rgba(227,179,65,.25))}
.kicker{font-family:'JetBrains Mono',monospace;font-size:11.5px;letter-spacing:.22em;
  text-transform:uppercase;color:#e3b341}
.head{font-family:'Instrument Serif',serif;font-size:32px;line-height:1.1;margin-top:5px}
.sub{font-family:'JetBrains Mono',monospace;font-size:11.5px;color:#b4aea0;margin-top:7px}
.dev{font-family:'Instrument Serif',serif;font-size:29px;line-height:1.28;margin-top:5px}
"""

CARDS = {
    # id: (w, h, html)
    "hook": (1180, 300, """
      <div style="text-align:center">
        <div class="kicker">the part everyone skips</div>
        <div style="font-family:'Instrument Serif',serif;font-size:58px;line-height:1.14;margin-top:16px">
          A kiosk robot has to decide<br><em>in front of the passenger.</em></div>
        <div class="sub" style="margin-top:18px;font-size:14px;letter-spacing:.06em">
          it cannot wait on a network round trip</div>
      </div>"""),
    "title": (1100, 380, """
      <div style="padding:34px 44px;background:rgba(7,7,6,.82);border:1px solid rgba(227,179,65,.22);border-radius:22px">
        <div class="kicker">proof of concept</div>
        <div style="font-family:'Instrument Serif',serif;font-size:74px;line-height:1;margin-top:14px">
          the <em>robot</em>.</div>
        <div style="font-size:17px;color:#b4aea0;margin-top:16px;max-width:760px">
          A terminal assistant on wheels that decides on the device, in three languages,
          and says out loud what it is doing.</div>
      </div>"""),
    "beat_voice_in": (760, 122, """
      <div class="bar"></div><div>
        <div class="kicker">voice in · you just ask</div>
        <div class="head">whisper-large-v3 · 180–250 ms</div>
        <div class="sub">recorded in the browser, transcribed on Groq</div></div>"""),
    "beat_voice_out": (760, 122, """
      <div class="bar"></div><div>
        <div class="kicker">voice out · its own voice</div>
        <div class="head">piper, on this machine · 110 ms</div>
        <div class="sub">the audio you hear is the audio the kiosk returned</div></div>"""),
    "beat_stages": (760, 122, """
      <div class="bar"></div><div>
        <div class="kicker">four stages · four clocks</div>
        <div class="head">safety · intent · gate · voice</div>
        <div class="sub">every number is from the turn running on screen</div></div>"""),
    "beat_refuse": (760, 122, """
      <div class="bar"></div><div>
        <div class="kicker">tier zero · rules, not a model</div>
        <div class="head">refused in 0 ms</div>
        <div class="sub">prohibited, medical, restricted, fraud · a person takes over</div></div>"""),
    "beat_medical": (760, 122, """
      <div class="bar"></div><div>
        <div class="kicker">it stops doing your errand</div>
        <div class="head">someone is coming to help</div>
        <div class="sub">the same guard fires in Hindi and Marathi</div></div>"""),
    "beat_stop": (760, 122, """
      <div class="bar"></div><div>
        <div class="kicker">stop</div>
        <div class="head">wheels locked · 0 ms</div>
        <div class="sub">also not a model decision</div></div>"""),
    "beat_hinglish": (760, 122, """
      <div class="bar"></div><div>
        <div class="kicker">hinglish in</div>
        <div class="head">hindi out</div>
        <div class="sub">same pipeline, no separate model per language</div></div>"""),
    "beat_marathi": (760, 122, """
      <div class="bar"></div><div>
        <div class="kicker">marathi · typed</div>
        <div class="head">answered in marathi</div>
        <div class="sub">the same pipeline, same local voice — no cloud in the loop</div></div>"""),
    "gloss_hi": (900, 150, """
      <div class="bar"></div><div>
        <div class="kicker">the robot, in hindi</div>
        <div class="dev">“I'm arranging wheelchair help for you.<br>Stay with me, they'll come here.”</div></div>"""),
    "gloss_food": (900, 150, """
      <div class="bar"></div><div>
        <div class="kicker">the robot, in marathi</div>
        <div class="dev">“The food court is ahead.<br>I'll take you there myself.”</div></div>"""),
    "gloss_gate": (900, 150, """
      <div class="bar"></div><div>
        <div class="kicker">the robot, in marathi</div>
        <div class="dev">“The gate is a short way from here.<br>Stay behind me, I'll take you.”</div></div>"""),
    "gloss_wash": (900, 150, """
      <div class="bar"></div><div>
        <div class="kicker">the robot, in marathi</div>
        <div class="dev">“The washroom is on my left.<br>Stay behind me, I'll take you.”</div></div>"""),
    "end": (1180, 470, """
      <div style="text-align:center">
        <div class="kicker">measured on a four-core cpu, no gpu</div>
        <div style="display:flex;gap:44px;justify-content:center;margin-top:26px">
          <div><div style="font-family:'Instrument Serif',serif;font-size:56px;color:#e3b341">83.3%</div>
            <div class="sub">recall, held out</div></div>
          <div><div style="font-family:'Instrument Serif',serif;font-size:56px;color:#e3b341">20/20</div>
            <div class="sub">language parity</div></div>
          <div><div style="font-family:'Instrument Serif',serif;font-size:56px;color:#e3b341">160 ms</div>
            <div class="sub">per turn</div></div>
        </div>
        <div style="font-size:16px;color:#b4aea0;margin-top:30px">
          safety head · intent head · gate · voice — all on the device,
          with the rules that refuse in zero milliseconds</div>
        <div class="sub" style="margin-top:22px;font-size:12.5px;letter-spacing:.08em">
          the parity number is the hand-written guard layer, not a fairness-trained model</div>
      </div>"""),
}


BAND_W, BAND_H = 1920, 214


def band(name: str, w: int, h: int, html: str) -> str:
    """A beat card rendered inside a full-width scrim band, so nothing shows through behind it."""
    return f"""
    <div style="position:relative;width:{BAND_W}px;height:{BAND_H}px;
      background:linear-gradient(180deg, rgba(7,7,6,.95) 0%, rgba(7,7,6,.80) 55%,
      rgba(7,7,6,.35) 82%, rgba(7,7,6,0) 100%)">
      <div class="card" style="position:absolute;left:{(BAND_W - w)//2}px;top:26px;
        width:{w}px;height:{h}px">{html}</div>
    </div>"""


BEATS = ("beat_voice_in", "beat_voice_out", "beat_stages", "beat_refuse", "beat_medical",
         "beat_stop", "beat_hinglish", "beat_marathi", "gloss_hi", "gloss_food", "gloss_gate",
         "gloss_wash")


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    made = []
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path="/usr/bin/chromium-browser", headless=True,
                              args=["--no-sandbox"])
        for name in BEATS:
            w, h, html = CARDS[name]
            pg = b.new_page(viewport={"width": BAND_W, "height": BAND_H}, device_scale_factor=2)
            pg.set_content(
                f"<html><head><style>{FONTS}{BASE % (w, h)}</style></head>"
                f"<body>{band(name, w, h, html)}</body></html>")
            pg.wait_for_timeout(700)
            pg.screenshot(path=str(OUT / f"band_{name}.png"), omit_background=True)
            made.append((f"band_{name}", BAND_W, BAND_H))
            pg.close()
        for name, (w, h, html) in CARDS.items():
            if name in BEATS:
                continue
            pg = b.new_page(viewport={"width": w, "height": h}, device_scale_factor=2)
            pg.set_content(
                f"<html><head><style>{FONTS}{BASE % (w, h)}</style></head>"
                f"<body><div class='card' style='width:{w}px;height:{h}px;"
                f"{'background:none;border:0;padding:0' if name in ('hook','title','end') else ''}'>"
                f"{html}</div></body></html>")
            pg.wait_for_timeout(700)
            pg.screenshot(path=str(OUT / f"{name}.png"), omit_background=True)
            made.append((name, w, h))
            pg.close()
        b.close()
    for n, w, h in made:
        print(f"  card: {n:16} {w}x{h} @2x")
    print(f"wrote {OUT}")
    (OUT / "sizes.json").write_text(json.dumps({n: [w, h] for n, w, h in made}, indent=1))


if __name__ == "__main__":
    main()
