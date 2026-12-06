# Research

Everything we looked up before committing to a design, what it said, and what changed as a result.
Kept as files rather than an archive so the reasoning is reviewable next to the code it produced.

| File | Subject | Where it landed |
|---|---|---|
| `01-model-research-2026-12-06.md` | the big round: Laya's per-option budget, one-checkpoint-vs-many, conformal risk control, SetFit, cascade-vs-router, what airport deployments publish | `docs/MODEL-ITERATIONS.md`, `src/setfit_intent.py`, `src/certify_safety.py` |
| `02-demo-film-research.md` | how technical demo films are actually structured | `tools/build_video4.py`, `artifacts/demo.mp4` |
| `03-performance-research.md` | why the 3D demo scene ran at 6.7 fps, measured cause by cause | the WebGL settings in `web/robot.js` |
| `04-voice-and-capture.md` | ASR configuration, and the browser capture defect for Indic audio | `server/app.py`, README §8 |

The rule applied throughout: when a measurement contradicted something in here, the measurement wins
and the document gets corrected in place rather than quietly rewritten. `01` contains such a
correction in its own text.
