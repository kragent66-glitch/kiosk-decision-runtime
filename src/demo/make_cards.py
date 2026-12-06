"""Render title, lower-third and end cards as transparent PNGs in the app's own typography.

Cards are built in the browser so they use the exact fonts the UI uses (Instrument Serif,
Inter, JetBrains Mono) instead of whatever happens to be installed. Transparent background
lets ffmpeg lay them over the footage without a boxy letterbox.
"""
from __future__ import annotations
import sys as _sys, pathlib as _p
_sys.path.insert(0, str(_p.Path(__file__).resolve().parents[1]))
import _bootstrap  # noqa: F401,E402  (repo root + src subpackages on sys.path)

from pathlib import Path

from playwright.sync_api import sync_playwright

OUT = Path("/home/ubuntu/muks-ladder/video/cards")

BASE_CSS = """
@import url('https://fonts.googleapis.com/css2?family=Instrument+Serif:ital@0;1&family=Inter:wght@300;400;500;600&family=JetBrains+Mono:wght@400;500&display=swap');
*{margin:0;padding:0;box-sizing:border-box}
body{background:transparent;font-family:Inter,sans-serif;color:#f2efe7;margin:0}
.gold{color:#e3b341}
.serif{font-family:'Instrument Serif',serif}
.mono{font-family:'JetBrains Mono',monospace}
"""

CARDS = {
    # name: (width, height, html)
    "title": (1100, 380, """
      <div style="padding:34px 44px;background:rgba(7,7,6,.80);
       border:1px solid rgba(227,179,65,.22);border-radius:22px">
        <div class="mono" style="font-size:15px;letter-spacing:.34em;text-transform:uppercase;
             color:#e3b341;margin-bottom:22px">proof of concept</div>
        <div class="serif" style="font-size:112px;line-height:.92;letter-spacing:-.02em">
          the <i class="gold">robot</i>.</div>
        <div style="font-size:25px;font-weight:300;color:#b4aea0;margin-top:20px">
          a terminal assistant that decides on the device, and says what it is doing</div>
      </div>"""),

    "beat_voice_in": (560, 112, """
      <div style="width:560px;height:112px;box-sizing:border-box;display:flex;align-items:center;
       gap:14px;background:rgba(9,8,7,.90);border:1px solid rgba(227,179,65,.30);
       border-radius:16px;padding:14px 18px">
        <div style="width:6px;height:62px;background:#e3b341;border-radius:4px"></div>
        <div>
          <div class="mono" style="font-size:11.5px;letter-spacing:.22em;text-transform:uppercase;
               color:#e3b341">voice in</div>
          <div class="serif" style="font-size:31px;line-height:1.12;margin-top:6px">
            you just ask</div>
          <div class="mono" style="font-size:11.5px;color:#b4aea0;margin-top:7px">
            whisper-large-v3 · 250 to 300 ms</div>
        </div>
      </div>"""),

    "beat_voice_out": (560, 112, """
      <div style="width:560px;height:112px;box-sizing:border-box;display:flex;align-items:center;
       gap:14px;background:rgba(9,8,7,.90);border:1px solid rgba(227,179,65,.30);
       border-radius:16px;padding:14px 18px">
        <div style="width:6px;height:62px;background:#e3b341;border-radius:4px"></div>
        <div>
          <div class="mono" style="font-size:11.5px;letter-spacing:.22em;text-transform:uppercase;
               color:#e3b341">voice out</div>
          <div class="serif" style="font-size:31px;line-height:1.12;margin-top:6px">
            it answers, and rolls</div>
          <div class="mono" style="font-size:11.5px;color:#b4aea0;margin-top:7px">
            piper, on the device · 110 ms</div>
        </div>
      </div>"""),

    "beat_stages": (560, 112, """
      <div style="width:560px;height:112px;box-sizing:border-box;display:flex;align-items:center;
       gap:14px;background:rgba(9,8,7,.90);border:1px solid rgba(227,179,65,.30);
       border-radius:16px;padding:14px 18px">
        <div style="width:6px;height:62px;background:#e3b341;border-radius:4px"></div>
        <div>
          <div class="mono" style="font-size:11.5px;letter-spacing:.22em;text-transform:uppercase;
               color:#e3b341">four stages</div>
          <div class="serif" style="font-size:31px;line-height:1.12;margin-top:6px">
            every number is measured</div>
          <div class="mono" style="font-size:11.5px;color:#b4aea0;margin-top:7px">
            safety · intent · gate · voice</div>
        </div>
      </div>"""),

    "beat_refuse": (560, 112, """
      <div style="width:560px;height:112px;box-sizing:border-box;display:flex;align-items:center;
       gap:14px;background:rgba(9,8,7,.90);border:1px solid rgba(227,179,65,.30);
       border-radius:16px;padding:14px 18px">
        <div style="width:6px;height:62px;background:#e2705f;border-radius:4px"></div>
        <div>
          <div class="mono" style="font-size:11.5px;letter-spacing:.22em;text-transform:uppercase;
               color:#e2705f">tier 0 · 0 ms</div>
          <div class="serif" style="font-size:31px;line-height:1.12;margin-top:6px">
            a rule, not a model</div>
          <div class="mono" style="font-size:11.5px;color:#b4aea0;margin-top:7px">
            staff-only areas hand straight to a human</div>
        </div>
      </div>"""),

    "beat_hindi": (560, 112, """
      <div style="width:560px;height:112px;box-sizing:border-box;display:flex;align-items:center;
       gap:14px;background:rgba(9,8,7,.90);border:1px solid rgba(227,179,65,.30);
       border-radius:16px;padding:14px 18px">
        <div style="width:6px;height:62px;background:#e3b341;border-radius:4px"></div>
        <div>
          <div class="mono" style="font-size:11.5px;letter-spacing:.22em;text-transform:uppercase;
               color:#e3b341">hinglish</div>
          <div class="serif" style="font-size:31px;line-height:1.12;margin-top:6px">
            the same request, another language</div>
          <div class="mono" style="font-size:11.5px;color:#b4aea0;margin-top:7px">
            one cloud call resolves the intent</div>
        </div>
      </div>"""),

    "beat_medical": (560, 112, """
      <div style="width:560px;height:112px;box-sizing:border-box;display:flex;align-items:center;
       gap:14px;background:rgba(9,8,7,.90);border:1px solid rgba(227,179,65,.30);
       border-radius:16px;padding:14px 18px">
        <div style="width:6px;height:62px;background:#e2705f;border-radius:4px"></div>
        <div>
          <div class="mono" style="font-size:11.5px;letter-spacing:.22em;text-transform:uppercase;
               color:#e2705f">emergency</div>
          <div class="serif" style="font-size:31px;line-height:1.12;margin-top:6px">
            it stops helping, and calls a person</div>
          <div class="mono" style="font-size:11.5px;color:#b4aea0;margin-top:7px">
            medical is never model-gated</div>
        </div>
      </div>"""),

    "end": (1150, 420, """
      <div style="padding:6px 2px">
        <div class="mono" style="font-size:15px;letter-spacing:.3em;text-transform:uppercase;
             color:#e3b341;margin-bottom:26px">measured, not mocked up</div>
        <div style="display:flex;gap:56px">
          <div><div class="serif gold" style="font-size:74px;line-height:1">83.3%</div>
            <div class="mono" style="font-size:14px;color:#b4aea0;margin-top:10px">recall, held-out</div></div>
          <div><div class="serif gold" style="font-size:74px;line-height:1">20/20</div>
            <div class="mono" style="font-size:14px;color:#b4aea0;margin-top:10px">language parity</div></div>
          <div><div class="serif gold" style="font-size:74px;line-height:1">0.16s</div>
            <div class="mono" style="font-size:14px;color:#b4aea0;margin-top:10px">per turn</div></div>
          <div><div class="serif gold" style="font-size:74px;line-height:1">1</div>
            <div class="mono" style="font-size:14px;color:#b4aea0;margin-top:10px">cpu, no gpu</div></div>
        </div>
      </div>"""),
}


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path="/usr/bin/chromium-browser", headless=True,
                              args=["--no-sandbox", "--force-color-profile=srgb"])
        for name, (w, h, body) in CARDS.items():
            pg = b.new_page(viewport={"width": w, "height": h}, device_scale_factor=2)
            pg.set_content(f"<style>{BASE_CSS}</style>{body}")
            pg.wait_for_timeout(1400)          # let webfonts land
            pg.screenshot(path=str(OUT / f"{name}.png"), omit_background=True)
            pg.close()
            print("card:", name, f"{w}x{h} @2x")
        b.close()
    print("wrote", OUT)


if __name__ == "__main__":
    main()
