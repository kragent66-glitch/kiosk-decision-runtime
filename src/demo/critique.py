"""Design review via a free vision model on OpenCode. No paid quota, no Gemini.

`opencode run -m opencode/mimo-v2.6-flash-free --file=shot.png` is the cheapest vision path
on this box: it is free, and it is a different model family from the Gemini tier the app
itself spends. The prompt is fixed so successive screenshots are judged by the same eye.
"""
from __future__ import annotations
import sys as _sys, pathlib as _p
_sys.path.insert(0, str(_p.Path(__file__).resolve().parents[1]))
import _bootstrap  # noqa: F401,E402  (repo root + src subpackages on sys.path)

import subprocess
import sys
from pathlib import Path

MODEL = "opencode/mimo-v2.6-flash-free"

DEFAULT_Q = (
    "You are reviewing a UI screenshot as a design critic. Be terse and concrete.\n"
    "1) Name every text element that is too small, low contrast, overlapping or clipped, "
    "with its location.\n"
    "2) Judge the 3D scene: is it bright enough, is the robot large enough to track, "
    "are its labels readable and un-collided?\n"
    "3) Name the three worst visual problems in order.\n"
    "Do not describe what the app does. Only what looks wrong."
)


def critique(image: str, question: str = DEFAULT_Q, model: str = MODEL,
             timeout: int = 420) -> str:
    p = Path(image).resolve()
    if not p.exists():
        raise SystemExit(f"no such image: {p}")
    cmd = ["opencode", "run", "-m", model, question, f"--file={p}"]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    out = (r.stdout or "").strip()
    if r.returncode != 0 and not out:
        raise SystemExit(f"opencode failed: {(r.stderr or '')[-400:]}")
    return out


if __name__ == "__main__":
    q = sys.argv[2] if len(sys.argv) > 2 else DEFAULT_Q
    print(critique(sys.argv[1], q))
