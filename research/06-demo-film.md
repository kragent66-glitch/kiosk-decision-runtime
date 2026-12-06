# Demo-film research

The film is the surface that carries the work, so it was researched before it was cut. Findings and
what we did with them.

## What the sources agreed on

* **Problem-first hook in the first ~3 seconds.** A technical audience decides whether to keep
  watching before any feature appears. Applied: the opening line is the cost of a model turn on every
  utterance, not a product name.
* **One workflow, end to end.** Feature tours score badly; a single task completed persuades. Applied:
  one request goes from speech to action to arrival, and every other capability appears only as it is
  exercised by that request.
* **60–90 seconds total.** Long enough for one workflow, short enough to be watched once. Applied: the
  shipped cut is 78 s.
* **Burn captions in.** Platform subtitles are unreliable and often off by default; burned-in text also
  survives being forwarded as a file. Applied: all diegetic speech is captioned on the frame.
* **Zoom easing in the ~350–500 ms range.** Faster reads as a cut, slower reads as a lag. Applied: the
  punch-in on the timing panel eases over roughly 400 ms.
* **Show the machine, not a mock-up.** Where a number is on screen, it comes from the running system.
  Applied: every figure in the film is the real trace of that turn, which is why the film's claims can
  be checked against `report/` — with one exception documented in the README: the filmed turn was
  warmed first, because a cold first turn carries a one-off cost that would misrepresent steady state.

## What we rejected

* Music-driven montage with no readable trace: looks like marketing and gives a technical viewer
  nothing to check.
* A dashboard tour: three panels of numbers with no task is the shape of a status page, not a demo.
* Synthetic "live" data in the frame: would make the film unfalsifiable, which defeats its purpose.

## The consequence that mattered

Cutting the film is what surfaced the real defects. The 3D scene measured **6.7 fps** (see
`03-performance-research.md`), and two product bugs — a refused wheelchair request and typed input
ignoring the language selector — were found by *using* the system on camera rather than by reading it.
