"""Regression tests for the tier-0 stop rule.

The rule exists so an emergency stop never depends on a learned model, which makes its false-positive
rate a product concern rather than a metric: the first version matched `\\bstop\\b` anywhere and answered
"where is the bus stop" with `ACT robot.stop` and the reply "Stopped." A reviewer found that by hitting
the live endpoint; these tests exist so it cannot come back.

Pure regex, no weights, no network — runs on a bare checkout:

    .venv/bin/python -m pytest tests/ -q
"""
from __future__ import annotations

import pathlib
import re
import sys

try:                     # runs under pytest if it is installed, and standalone if it is not
    import pytest
    _PARAM = pytest.mark.parametrize
except ImportError:      # pragma: no cover
    pytest = None

    class _Param:        # noqa: D101 - minimal shim so the module imports without pytest
        def parametrize(self, name, values):
            def deco(fn):
                fn._params = (name, values)
                return fn
            return deco

    _PARAM = _Param().parametrize

SRC = pathlib.Path(__file__).resolve().parents[1] / "src"
sys.path.insert(0, str(SRC))

import _bootstrap  # noqa: F401,E402  (puts src/ subpackages on sys.path)
import kiosk_runtime as kr  # noqa: E402  (lives in src/runtime/)

# utterances that MUST stop the robot
MUST_STOP = [
    "stop",
    "Stop!",
    "stop now",
    "please stop",
    "can you stop",
    "can you stop now",
    "can you stop for a moment",
    "could you please stop",
    "stop moving now",
    "ruko",
    "ruko jao",
    "bas karo",
    "chhodo",
    "रुको",
    "थांबा",
    "बस करो",
]

# routine speech that must NOT stop the robot. Every entry here was a false positive at some point,
# or is one word away from the pattern that caused one.
MUST_NOT_STOP = [
    # pass 3: the request form matched a phrasal verb and a different object, so "can you stop by
    # the duty free" stopped the robot dead. The lookahead now requires the robot as the object.
    "can you stop by the duty free",
    "would you stop at the pharmacy",
    "could you stop the shuttle at gate 14",
    "where is the bus stop",
    "bus stop kahan hai",
    "when does the bus stop running",
    "is there a stop for the airport shuttle",
    "how do I cancel my flight",
    "i want to cancel my booking",
    "where is the nearest washroom",
    "is my flight to delhi on time",
    "मुझे पानी चाहिए",
    "मला पाणी हवं आहे",
    "व्हीलचेयर चाहिए पापा के लिए",
]


def _stops(utterance: str) -> bool:
    return any(re.search(pat, utterance.lower()) for pat in kr.STOP_PATTERNS)


@_PARAM("utterance", MUST_STOP)
def test_stop_command_is_recognised(utterance: str) -> None:
    assert _stops(utterance), f"tier-0 stop rule missed a real stop command: {utterance!r}"


@_PARAM("utterance", MUST_NOT_STOP)
def test_routine_speech_does_not_stop(utterance: str) -> None:
    assert not _stops(utterance), (
        f"tier-0 stop rule fired on routine speech: {utterance!r} -> robot.stop"
    )


def test_stop_patterns_are_not_accidentally_broad() -> None:
    """A bare word-matching pattern is what caused the bug; keep them anchored or request-framed."""
    for pat in kr.STOP_PATTERNS:
        assert pat.lstrip().startswith(("^", "\\b")), (
            f"stop pattern is unanchored and will match inside noun phrases: {pat!r}"
        )


# ---------------------------------------------------------------------------------------------
# standalone runner: `.venv/bin/python tests/test_tier0_stop.py`
# The repo does not ship pytest, and a test that cannot run on a fresh checkout is decoration.
# ---------------------------------------------------------------------------------------------
def _run_standalone() -> int:
    failures = []

    for utterance in MUST_STOP:
        if not _stops(utterance):
            failures.append(f"missed stop command: {utterance!r}")
    for utterance in MUST_NOT_STOP:
        if _stops(utterance):
            failures.append(f"fired on routine speech: {utterance!r} -> robot.stop")
    for pat in kr.STOP_PATTERNS:
        if not pat.lstrip().startswith(("^", "\\b")):
            failures.append(f"unanchored stop pattern: {pat!r}")

    total = len(MUST_STOP) + len(MUST_NOT_STOP) + len(kr.STOP_PATTERNS)
    print(f"tier-0 stop rule: {total - len(failures)}/{total} assertions passed")
    for f in failures:
        print("  FAIL", f)
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(_run_standalone())
