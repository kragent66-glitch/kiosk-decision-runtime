"""Measure the rendered page instead of asking a model what it thinks of it.

Design review by screenshot is unreliable and, on this box, expensive. Geometry is not an
opinion: overlaps, clipped text, sub-legible type, low contrast and cramped tap targets are
all computable from the DOM. This prints violations with the element and the number, so a
fix is verifiable rather than hoped for.

Usage: python check_layout.py [url] [--width 1440] [--height 980]
"""
from __future__ import annotations
import sys as _sys, pathlib as _p
_sys.path.insert(0, str(_p.Path(__file__).resolve().parents[1]))
import _bootstrap  # noqa: F401,E402  (repo root + src subpackages on sys.path)

import json
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

URL = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8099"
W = 1440
H = 980
for i, a in enumerate(sys.argv):
    if a == "--width":
        W = int(sys.argv[i + 1])
    if a == "--height":
        H = int(sys.argv[i + 1])

# contrast is computed on the *composited* background, so walk ancestors for the first
# non-transparent fill rather than assuming the body colour
PROBE = r"""
() => {
  const out = {overlaps: [], clipped: [], tiny: [], contrast: [], small_targets: [],
               overflow: [], boxes: 0, text: {}};
  const rect = el => el.getBoundingClientRect();
  const label = el => el.id ? '#' + el.id
    : el.className && typeof el.className === 'string' ? el.tagName.toLowerCase() + '.' + el.className.split(' ')[0]
    : el.tagName.toLowerCase();

  const seen = [...document.querySelectorAll('body *')].filter(el => {
    const s = getComputedStyle(el);
    if (s.display === 'none' || s.visibility === 'hidden' || +s.opacity === 0) return false;
    const r = rect(el);
    return r.width > 1 && r.height > 1;
  });

  const parse = c => {
    const m = c.match(/rgba?\(([^)]+)\)/);
    if (!m) return null;
    const p = m[1].split(',').map(Number);
    return {r: p[0], g: p[1], b: p[2], a: p.length > 3 ? p[3] : 1};
  };
  const lum = ({r, g, b}) => {
    const f = v => { v /= 255; return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); };
    return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b);
  };
  const bgOf = el => {
    let n = el;
    while (n && n !== document.documentElement) {
      const c = parse(getComputedStyle(n).backgroundColor);
      if (c && c.a > 0.55) return c;
      n = n.parentElement;
    }
    return parse(getComputedStyle(document.body).backgroundColor) || {r: 0, g: 0, b: 0, a: 1};
  };

  // 1. overlap between positioned siblings inside the stage
  const stage = document.querySelector('.stage');
  if (stage) {
    const kids = [...stage.children].filter(k => getComputedStyle(k).position === 'absolute');
    for (let i = 0; i < kids.length; i++) {
      for (let j = i + 1; j < kids.length; j++) {
        const a = rect(kids[i]), b = rect(kids[j]);
        const ox = Math.min(a.right, b.right) - Math.max(a.left, b.left);
        const oy = Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top);
        if (ox > 2 && oy > 2) out.overlaps.push({a: label(kids[i]), b: label(kids[j]),
          ox: Math.round(ox), oy: Math.round(oy)});
      }
    }
  }

  // 2. horizontally clipped text and 3. sub-legible type
  for (const el of seen) {
    const s = getComputedStyle(el);
    const hasText = [...el.childNodes].some(n => n.nodeType === 3 && n.textContent.trim());
    if (hasText) {
      if (el.scrollWidth - el.clientWidth > 2 && el.clientWidth > 0) {
        out.clipped.push({el: label(el), over: el.scrollWidth - el.clientWidth,
                          text: el.textContent.trim().slice(0, 40)});
      }
      const fs = parseFloat(s.fontSize);
      if (fs && fs < 10.5) out.tiny.push({el: label(el), px: fs,
                                          text: el.textContent.trim().slice(0, 30)});
      const fg = parse(s.color), bg = bgOf(el);
      if (fg && bg) {
        const l1 = lum(fg), l2 = lum(bg);
        const ratio = (Math.max(l1, l2) + 0.05) / (Math.min(l1, l2) + 0.05);
        if (ratio < 3.0) out.contrast.push({el: label(el), ratio: +ratio.toFixed(2),
                                            text: el.textContent.trim().slice(0, 34)});
      }
    }
  }

  // 4. tap targets
  for (const el of document.querySelectorAll('button, select, input, summary')) {
    const r = rect(el);
    if (r.width < 34 || r.height < 32) out.small_targets.push({el: label(el),
      w: Math.round(r.width), h: Math.round(r.height)});
  }

  // 5. overflow of panels and the document
  out.overflow.push({el: 'document', over: document.documentElement.scrollWidth - window.innerWidth});
  for (const el of seen) {
    if (el.scrollWidth - el.clientWidth > 2 && el.clientWidth > 40) {
      const r = rect(el);
      if (r.height > 20) out.overflow.push({el: label(el), over: el.scrollWidth - el.clientWidth});
    }
  }

  // 6. busyness: how many bordered surfaces compete for attention
  for (const el of seen) {
    const s = getComputedStyle(el);
    if (parseFloat(s.borderTopWidth) > 0 && s.borderTopStyle !== 'none'
        && parseFloat(s.borderTopWidth) < 3) out.boxes++;
  }

  const pick = sel => { const e = document.querySelector(sel); return e ? e.textContent.trim().slice(0, 120) : null; };
  out.text.h1 = pick('h1'); out.text.headline = pick('#verdict');
  out.text.says = pick('#says'); out.text.cap = pick('#rcap');
  out.text.story = pick('#story'); out.text.facts = pick('.facts');
  return out;
}
"""


def main() -> None:
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path="/usr/bin/chromium-browser", headless=True,
                             args=["--no-sandbox", "--enable-unsafe-swiftshader",
                                   "--use-gl=swiftshader"])
        pg = b.new_page(viewport={"width": W, "height": H})
        errs: list[str] = []
        pg.on("console", lambda m: errs.append(m.text) if m.type == "error" else None)
        pg.goto(URL, wait_until="load", timeout=90000)
        pg.wait_for_timeout(3800)
        pg.fill("#q", "where is the nearest washroom")
        pg.click("#go")
        pg.wait_for_function('document.querySelector("#rstate").textContent!=="IDLE"', timeout=60000)
        pg.wait_for_timeout(1500)
        m = pg.evaluate(PROBE)
        pg.screenshot(path=f"/tmp/layout_{W}.png", full_page=True)
        b.close()

    print(f"== layout audit @ {W}x{H} ==")
    print(f"console errors: {errs[:3] if errs else 'none'}")
    print(f"bordered surfaces (busyness): {m['boxes']}")

    def show(name, rows, fmt=str):
        if not rows:
            print(f"  {name}: clean")
            return
        print(f"  {name}: {len(rows)}")
        for r in rows[:12]:
            print("    " + fmt(r))

    show("overlaps in stage", m["overlaps"],
         lambda r: f"{r['a']} over {r['b']} by {r['ox']}x{r['oy']}px")
    show("clipped text", m["clipped"], lambda r: f"{r['el']} over by {r['over']}px: {r['text']!r}")
    show("tiny type", m["tiny"], lambda r: f"{r['el']} at {r['px']}px: {r['text']!r}")
    show("low contrast", m["contrast"], lambda r: f"{r['el']} {r['ratio']}:1 {r['text']!r}")
    show("small targets", m["small_targets"], lambda r: f"{r['el']} {r['w']}x{r['h']}")
    bad = [r for r in m["overflow"] if r["over"] > 1]
    show("overflow", bad, lambda r: f"{r['el']} +{r['over']}px")

    print("\n== text as rendered ==")
    for k, v in m["text"].items():
        print(f"  {k}: {v!r}")
    Path("/tmp/layout_audit.json").write_text(json.dumps(m, indent=1))
    print("\nwrote /tmp/layout_audit.json")


if __name__ == "__main__":
    main()
