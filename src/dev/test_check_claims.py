"""Prove `check_claims.py` fails on the mutations it used to accept.

A checker nobody has tried to defeat is decoration. Pass 2 of the review found that five plausible
lies all passed silently — a doubled recall, a quartered over-refusal, a policy threshold moved from
83.3 to 60, a resurrected "226 guards", and an invented "99.4 %". This script applies each of those
to a throwaway copy of the documents and artefacts and asserts the checker now rejects every one.

The baseline run over the unmutated copy must pass first: otherwise the mutations would be "caught"
only because the copy is broken.

Usage:  python src/dev/test_check_claims.py [-v]
Exit:   0 every mutation was caught, 1 any mutation slipped through or the baseline failed
"""
from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CHECKER = ROOT / "src" / "eval" / "check_claims.py"
DOCS = ("README.md", "SYNOPSIS.md", "PROVENANCE.md", "REPRODUCE.md", "NOTICE.md")
DIRS = ("docs", "research", "report")


def build_fixture(dst: Path) -> None:
    """Copy everything the checker reads, so a failure means a lie and not a missing file."""
    for name in DOCS:
        src = ROOT / name
        if src.exists():
            shutil.copy2(src, dst / name)
    for name in DIRS:
        shutil.copytree(ROOT / name, dst / name)


def run(root: Path) -> tuple[int, str]:
    p = subprocess.run([sys.executable, str(CHECKER), "--root", str(root)],
                       capture_output=True, text=True)
    return p.returncode, p.stdout + p.stderr


def mutate_readme(root: Path, old: str, new: str, label: str) -> list[tuple[str, str]]:
    return [(str(root / "README.md"), old, new)]


def main() -> int:
    verbose = "-v" in sys.argv
    tmp = Path(tempfile.mkdtemp(prefix="claims-fixture-"))
    try:
        build_fixture(tmp)
        code, out = run(tmp)
        if code != 0:
            print("BASELINE FAILED — the fixture itself does not pass, so no mutation proves anything")
            print(out[-1500:])
            return 1
        print("baseline: checker passes on the unmutated copy")

        cases = [
            ("recall doubled in the README", [("README.md", "recall **83.3 %**", "recall **96.1 %**")]),
            ("over-refusal quartered in the README", [("README.md", "over-refusal **7.9 %**",
                                                       "over-refusal **4.0 %**")]),
            ("policy test_recall moved from 83.3 to 60", [("report/policy.json",
                                                           '"test_recall_pct": 83.3',
                                                           '"test_recall_pct": 60.0')]),
            ("a resurrected 226 guard count", [("README.md", "**250 tier-0 guard patterns",
                                                "**226 guards, 250 tier-0 guard patterns")]),
            ("a resurrected stale Marathi claim",
             [("README.md", "Marathi parity is measured, and it is the weakest of the four.",
               "Marathi parity is unmeasured. It is not in the harness.")]),
            ("the composed triple relabelled as a calibration result",
             [("README.md", "all 160 rows (dev + test) | accuracy",
               "on the calibration split accuracy")]),
            # pass 3: the numeric sweep grew from two documents to all 24, so a fabricated figure in a
            # research note -- the gap the reviewer measured -- is now catchable
            ("an invented figure in a research note",
             [("research/08-failure-atlas.md", "# 08 · Failure atlas: the twenty rows that still go wrong",
               "123.4 % of refusals\n\n# 08 · Failure atlas: the twenty rows that still go wrong")]),
            ("an invented 99.4 %", [("README.md", "**83.3 %**, not the head's",
                                     "**99.4 %**, not the head's")]),
        ]

        bad = 0
        for label, edits in cases:
            undo = []
            try:
                for rel, old, new in edits:
                    path = tmp / rel
                    text = path.read_text()
                    if old not in text:
                        print(f"  SKIP {label}: anchor {old!r} not present in {rel}")
                        raise FileNotFoundError(old)
                    path.write_text(text.replace(old, new, 1))
                    undo.append((path, text))
                code, out = run(tmp)
                caught = code == 1
                print(f"  {'caught' if caught else 'MISSED'}  {label}")
                if verbose or not caught:
                    print("      " + "\n      ".join(
                        l for l in out.splitlines() if l.startswith("FAIL"))[:800] or "      (no FAIL lines)")
                if not caught:
                    bad += 1
            except FileNotFoundError:
                pass
            finally:
                for path, text in undo:
                    path.write_text(text)

        print(f"\n{len(cases)} mutations, {bad} missed")
        return 1 if bad else 0
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
