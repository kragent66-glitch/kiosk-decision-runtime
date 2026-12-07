"""Mirror the whole project into the publishable repo, minus the things that must not ship.

Everything we built goes in: frontend, training code, research notes, measurements, both films.
What stays out is only what cannot go in a git repository or should never be committed:
model weights (13 GB), training checkpoints (1.4 GB), the raw screen recordings behind the films
(150 MB of webm), caches, and __pycache__.

Checkpoint *configs* are copied - they are the training provenance and they are a few KB each.
"""
from __future__ import annotations
import sys as _sys, pathlib as _p
_sys.path.insert(0, str(_p.Path(__file__).resolve().parents[1]))
import _bootstrap  # noqa: F401,E402  (repo root + src subpackages on sys.path)

import hashlib
import json
import shutil
from pathlib import Path

SRC = Path("/home/ubuntu/muks-ladder")
OUT = Path("/home/ubuntu/muks-ladder-release")

# directories copied wholesale
MIRROR = [
    "src",          # runtime/, models/, data/, eval/, demo/, dev/, publish/ + the package map
    "web",          # the frontend: index.html, robot.js, vendor/three, app.py
    "docs",
    "research",
    "report",
    "data",
    "scripts",
    "tests",        # regression tests, incl. test_tier0_stop.py (runs without pytest installed)
]
# top-level files copied wholesale, by suffix, excluding scratch by name
SKIP_NAMES = {".env", "COVER-NOTE.md"}
SKIP_DIR_PARTS = {"__pycache__", ".venv", "node_modules", ".git"}
# video: keep the films, the card assets, the audio the system heard, the marks - not the footage
VIDEO_DIRS = ["cards", "cards2", "voices"]
VIDEO_FILES = ["demo.mp4", "demo_1080.mp4", "muks_demo.mp4", "README.md"]
# suffix-less / dot files that still belong in the repo
EXTRA_FILES = {"LICENSE", ".gitignore", "NOTICE.md", "Dockerfile", "Makefile"}


def sha(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()[:16]


def skip(p: Path) -> bool:
    return bool(SKIP_DIR_PARTS & set(p.parts)) or p.name in SKIP_NAMES


def copy_tree(src: Path, dst: Path, limit_mb: float = 60) -> tuple[int, int]:
    n = size = 0
    for p in src.rglob("*"):
        if p.is_dir() or skip(p):
            continue
        # relative to the subtree being copied, so cards/voices land under artifacts/, not video/
        rel = Path(dst).relative_to(OUT) / p.relative_to(src)
        if p.stat().st_size > limit_mb * 1e6:
            print(f"  skipped (too large): {rel} {p.stat().st_size/1e6:.1f} MB")
            continue
        (OUT / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(p, OUT / rel)
        n += 1
        size += p.stat().st_size
    return n, size


def main() -> int:
    if OUT.exists():
        # clear the tree but keep .git: wiping the repository on every rebuild loses the remote
        for child in OUT.iterdir():
            if child.name == ".git":
                continue
            shutil.rmtree(child) if child.is_dir() else child.unlink()
    OUT.mkdir(parents=True, exist_ok=True)
    total = 0
    for d in MIRROR:
        if (SRC / d).exists():
            n, s = copy_tree(SRC / d, OUT / d)
            print(f"{d:10} {n:4} files  {s/1e6:6.1f} MB")
            total += n

    n = 0
    for p in sorted(SRC.glob("*")):
        if p.is_file() and p.parent == SRC and not skip(p) and (
                p.suffix in (".md", ".txt") or p.name in EXTRA_FILES):
            dest = OUT / p.name
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(p, dest)
            n += 1
    print(f"{'top-level':10} {n:4} files")
    total += n

    (OUT / "artifacts").mkdir(exist_ok=True)
    for name in VIDEO_FILES:
        p = SRC / "video" / name
        if p.exists():
            shutil.copy2(p, OUT / "artifacts" / name)
    for d in VIDEO_DIRS:
        p = SRC / "video" / d
        if p.exists():
            n2, s2 = copy_tree(p, OUT / "artifacts" / d, limit_mb=8)
            print(f"artifacts/{d:8} {n2:4} files  {s2/1e6:6.1f} MB")
            total += n2
    # the recording marks are the provenance for every scene in the film
    for name in ("sessions.json", "session.json"):
        p = SRC / "video" / "raw2" / name
        if p.exists():
            shutil.copy2(p, OUT / "artifacts" / name)

    # checkpoint configs: the training provenance, without the weights
    rows = []
    for m in sorted((SRC / "models").glob("*")):
        if not m.is_dir() or m.name == "piper":
            continue
        cfgdir = OUT / "models" / "configs" / m.name
        cfgdir.mkdir(parents=True, exist_ok=True)
        for name in ("rl_agent_config.json", "questions.json", "train_report.json", "config.json"):
            p = m / name
            if p.exists():
                shutil.copy2(p, cfgdir / name)
        files = [f for f in m.rglob("*") if f.is_file()]
        rows.append({
            "checkpoint": f"models/{m.name}",
            "files": len(files),
            "size_mb": round(sum(f.stat().st_size for f in files) / 1e6, 1),
            "rl_agent_config_sha256_16": sha(m / "rl_agent_config.json")
            if (m / "rl_agent_config.json").exists() else None,
        })
    (OUT / "models").mkdir(exist_ok=True)
    (OUT / "models" / "MANIFEST.json").write_text(json.dumps(rows, indent=1))
    md = ["# Checkpoint manifest", "",
          "Weights are **not** in this repository (13 GB). Each checkpoint's training configuration",
          "**is**: `models/configs/<name>/` holds the `rl_agent_config.json` the run recorded,",
          "including the full `training.laya_train` block, plus its question definition and in-sample",
          "train report. `src/models/train_safety.py` replays that configuration through `laya-train`.",
          "",
          "The hash column is the sha256 (first 16 hex) of `rl_agent_config.json`. A checkpoint",
          "without one (`setfit-intent`) was not trained through the `laya-train` CLI; its training",
          "code is `src/models/setfit_intent.py`.", "",
          "| checkpoint | files | size (MB) | training config sha256 (16) |",
          "|---|---|---|---|"]
    for r in rows:
        md.append(f"| `{r['checkpoint']}` | {r['files']} | {r['size_mb']} | "
                  f"`{r['rl_agent_config_sha256_16'] or '—'}` |")
    (OUT / "models" / "MANIFEST.md").write_text("\n".join(md) + "\n")
    print(f"\ncheckpoint configs: {len(rows)}")
    print(f"total files mirrored: {total}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
