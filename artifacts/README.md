# Artifacts

The demo surface: three film cuts, the card assets used to build them, and the audio the system
actually heard. Nothing here is evidence for a number — every figure in the film comes from
`report/` (see `README.md` §1). This file exists so the three cuts are distinguishable.

## Film cuts

| file | duration | what it is | cited by |
|---|---|---|---|
| `demo.mp4` | 78.2 s | **the shipped film** — one workflow end to end, captions burned in | `README.md` §9, `docs/RESEARCH-IMPACT.md` |
| `demo_1080.mp4` | 88.6 s | the 1080p re-cut; longer because the scenes were re-timed for the larger frame | `research/06-demo-film.md` |
| `muks_demo.mp4` | 44.0 s | the early short cut, kept for provenance — not the film referred to in the docs | — |

## Cards

`cards/` and `cards2/` both contain `beat_medical.png`, `beat_refuse.png`, `beat_stages.png`,
`beat_voice_in.png`, `beat_voice_out.png` and `end.png`. `cards2/` is the generation used by the
shipped film; `cards/` is the superseded set and is kept only because the earlier cut references it.
If you are looking for the assets that produced `demo.mp4`, use `cards2/`.

## Audio

The recordings under the session directories are the takes the film used, including the Marathi beat,
which is **typed rather than spoken** — through the browser capture path the sentence `मला पाणी हवं आहे`
comes back Hindi-leaning, so a spoken take would have misrepresented what the machine heard. README
§8 documents the defect; `video/raw2/sessions.json` is the recording provenance.
