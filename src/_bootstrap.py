"""Path bootstrap for anything run from a src/ subpackage.

Two problems this solves, both caused by moving modules out of one flat directory:

1. `import guards` from `src/eval/sweep_system.py` only resolves if `src/runtime` is on sys.path.
2. `ROOT = Path(__file__).parent` silently became the subpackage, so every `ROOT / "report"` path
   pointed at nothing.

`ROOT` here is found by walking up until a directory containing both `README.md` and `report/` shows
up, so a checkout can live anywhere.
"""
from __future__ import annotations

import sys
from pathlib import Path

SRC = Path(__file__).resolve().parent


def _find_root(start: Path) -> Path:
    for cand in [start, *start.parents]:
        if (cand / "report").is_dir() and (cand / "README.md").exists():
            return cand
    return SRC.parent


ROOT = _find_root(SRC)

# every subpackage on sys.path, so the experiment scripts can import each other by bare name
for d in (SRC, *sorted(p for p in SRC.iterdir() if p.is_dir() and not p.name.startswith("__"))):
    if str(d) not in sys.path:
        sys.path.insert(0, str(d))
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

PRELUDE = (
    "import sys as _sys, pathlib as _p\n"
    "_sys.path.insert(0, str(_p.Path(__file__).resolve().parents[1]))\n"
    "import _bootstrap  # noqa: F401,E402  (repo root + src subpackages on sys.path)\n"
)
