# Performance research: why the demo scene ran at 6.7 fps

Measured on the deployment box (4 ARM cores, no GPU, software WebGL via SwiftShader) at 1920×1080.

**Provenance note (2026-12-07):** the "before" table below is a **historical** measurement. Its probe
output was not retained — `report/perf.json` held null placeholders until the probe was re-run on
2026-12-07, and the numbers it holds now are the *after* state below. The before/after comparison is
kept because the four causes were identified by measurement at the time; treat the 149 ms / 6.7 fps
figures as recorded-then, not reproducible-now.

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
| state-signature gate (position, rotation, state, target, route, camera) | an idle **focus view** falls to ~15 draws/s, an idle **dashboard** to **0** draws; simulation still runs every rAF |

Result (re-measured 2026-12-07 against the live scene, `report/perf.json`): focus view 1920×1080 at
~**14.8 draws/s** idle (59 draws in a 4 s window) and ~**14.3 draws/s** while driving, **0.66 ms** /
**0.53 ms** of JavaScript per draw; dashboard view **0 draws** idle, ~21 draws/s moving. The idle
figure is a draw-rate, not zero — the old unconditional 60 fps redraw is gone, replaced by a
~15 draws/s cadence. `render: null` in the file means `window.__renderer` is not exposed, so draw
*calls* per frame are not recorded; draw rate and JS time per draw are. The same run recorded
`robot_api: false`: the probe page did not expose the robot API either, so **these are draw-rate and
per-draw JS figures from a SwiftShader software rasteriser at `dpr: 1`, not a GPU frame budget and not
a frame-time measurement of the full scene with the robot loaded.** The 0-draw row is the dashboard;
in the focus view the gate still leaves a ~15 draws/s cadence rather than 0, and the probe file does
not record enough (no `__renderer`, no per-frame state) to say which signature component kept
changing. That gap is stated here rather than smoothed over.

## The mistake worth recording

The first version of the gate skipped the *simulation* when nothing had changed. Nothing could then
ever change, because the simulation is the only thing that changes anything — the robot froze in
place while the page reported no errors. Found by measuring draws instead of trusting that "no
errors" meant "working". The fix is to always simulate and gate only the draw.

Measurements: `report/perf.json`, methodology in `src/demo/measure_perf.py` (run against the live
service on `127.0.0.1:8099`).
