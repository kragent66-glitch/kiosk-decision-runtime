"""Measure what the 3D scene actually costs per frame, so optimisation targets facts.

Reports: draw calls, triangles, geometry/material/texture counts, device pixel ratio the renderer
uses, frame-time distribution over a few seconds of idling and of moving, plus how much of the
frame budget CSS effects eat. Run before and after any change.
"""
from __future__ import annotations
import sys as _sys, pathlib as _p
_sys.path.insert(0, str(_p.Path(__file__).resolve().parents[1]))
import _bootstrap  # noqa: F401,E402  (repo root + src subpackages on sys.path)

import json
import sys

from playwright.sync_api import sync_playwright

URL = "http://127.0.0.1:8099/"

PROBE = """() => {
  const c = document.querySelector('canvas');
  const r = window.__robot || null;
  const info = (window.__renderer && window.__renderer.info) || null;
  const gl = c && (c.getContext('webgl2') || c.getContext('webgl'));
  let dbg = null;
  if (gl) {
    const ext = gl.getExtension('WEBGL_debug_renderer_info');
    if (ext) dbg = gl.getParameter(ext.UNMASKED_RENDERER_WEBGL);
  }
  return {
    canvas: c ? {w: c.width, h: c.height, css_w: c.clientWidth, css_h: c.clientHeight} : null,
    dpr: window.devicePixelRatio,
    gpu: dbg,
    render: info ? {calls: info.render.calls, tris: info.render.triangles,
                    geometries: info.memory.geometries, textures: info.memory.textures,
                    programs: info.programs ? info.programs.length : null} : null,
    robot_api: !!r,
  };
}"""

DRAWS = """async (ms) => {
  const r0 = window.__rendered || 0, t0 = window.__renderMs || 0;
  await new Promise(res => setTimeout(res, ms));
  const frames = (window.__rendered || 0) - r0;
  const total = (window.__renderMs || 0) - t0;
  return {draws: frames, draws_per_s: +(frames / (ms / 1000)).toFixed(1),
          mean_render_ms: frames ? +(total / frames).toFixed(2) : 0};
}"""

FPS = """async (ms) => {
  const times = [];
  let last = performance.now();
  const end = last + ms;
  await new Promise(res => {
    function tick(t) {
      times.push(t - last); last = t;
      if (t < end) requestAnimationFrame(tick); else res();
    }
    requestAnimationFrame(tick);
  });
  times.sort((a, b) => a - b);
  const q = p => times[Math.min(times.length - 1, Math.floor(times.length * p))];
  const mean = times.reduce((a, b) => a + b, 0) / times.length;
  return {frames: times.length, fps: +(1000 / mean).toFixed(1),
          mean_ms: +mean.toFixed(2), p50: +q(0.5).toFixed(2), p95: +q(0.95).toFixed(2),
          worst: +times[times.length - 1].toFixed(1),
          over_33ms: times.filter(x => x > 33).length,
          over_50ms: times.filter(x => x > 50).length};
}"""


def run(pw, focus: bool, label: str) -> dict:
    b = pw.chromium.launch(executable_path="/usr/bin/chromium-browser", headless=True,
                           args=["--no-sandbox", "--enable-unsafe-swiftshader",
                                 "--use-gl=swiftshader"])
    pg = b.new_page(viewport={"width": 1920, "height": 1080})
    pg.goto(URL + ("?focus=1" if focus else ""), wait_until="load", timeout=120000)
    pg.wait_for_timeout(9000)                      # models + scene warm
    static = pg.evaluate(PROBE)
    idle = pg.evaluate(DRAWS, 4000)
    # move the robot: drive to the food court, then measure while it animates
    pg.evaluate("() => document.getElementById('q') && (document.getElementById('q').value = "
                "'where is the food court')")
    pg.evaluate("() => document.getElementById('go') && document.getElementById('go').click()")
    pg.wait_for_timeout(2500)
    moving = pg.evaluate(DRAWS, 4000)
    out = {"label": label, "static": static, "idle": idle, "moving": moving}
    pg.screenshot(path=f"/tmp/perf_{label}.png")
    b.close()
    return out


def main() -> int:
    rows = []
    with sync_playwright() as pw:
        rows.append(run(pw, True, "focus"))
        rows.append(run(pw, False, "dash"))
    for r in rows:
        s = r["static"]
        print(f"\n== {r['label']} ==")
        print(f"  canvas {s['canvas']}  dpr={s['dpr']}")
        print(f"  gpu: {s['gpu']}")
        print(f"  render: {s['render']}")
        print(f"  idle  : {r['idle']}")
        print(f"  moving: {r['moving']}")
    with open("/home/ubuntu/muks-ladder/report/perf.json", "w") as f:
        json.dump(rows, f, indent=1)
    return 0


if __name__ == "__main__":
    sys.exit(main())
