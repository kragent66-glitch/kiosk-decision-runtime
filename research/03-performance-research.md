# Performance research: why the demo scene ran at 6.7 fps

Measured on the deployment box (4 ARM cores, no GPU, software WebGL via SwiftShader) at 1920×1080.

## Before

| view | frame time | fps |
|---|---|---|
| full-bleed robot (focus mode) | **149 ms** | 6.7 |
| dashboard (1035×646) | 59 ms | 17 |

## The four costs, in order of how much they mattered

1. **MSAA at device pixel ratio 2.** `setPixelRatio(min(dpr, 2))` with `antialias: true` renders
   3840×2160 — 8.3 M pixels — for a flat, low-poly, untextured scene. Anti-aliasing is solving a
   problem this art style barely has.
2. **A PCF soft shadow map.** An extra full scene render per frame plus a 1024² depth texture, for a
   robot standing on a floor at a fixed camera angle.
3. **Unconditional 60 fps redraws of an idle scene.** A kiosk sits still most of the time; the loop
   was repainting identical frames.
4. **`backdrop-filter: blur` on panels composited over a live WebGL canvas**, plus a full-screen
   animated grain layer. The compositor re-blurs the scene underneath on every frame.

## After

| change | effect |
|---|---|
| shadows off; the robot already carried a painted contact blob | removes a full render pass |
| pixel ratio capped at 1.25, MSAA kept | 8.3 M px → 3.0 M px, edges still clean |
| geometry segments halved | fewer vertices on every curve |
| blurs and grain removed | no per-frame compositor work over the canvas |
| state-signature gate (position, rotation, state, target, route, camera) | idle draws **0** frames; simulation still runs every rAF |

Result: idle **0 draws**, ~14 draws/s while driving (30 fps cap, rAF-throttled by the software
rasteriser), **0.6 ms** of JavaScript per draw.

## The mistake worth recording

The first version of the gate skipped the *simulation* when nothing had changed. Nothing could then
ever change, because the simulation is the only thing that changes anything — the robot froze in
place while the page reported no errors. Found by measuring draws instead of trusting that "no
errors" meant "working". The fix is to always simulate and gate only the draw.

Measurements: `report/perf.json`, methodology in `src/measure_perf.py`.
