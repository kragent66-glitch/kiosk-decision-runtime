"""MCP server exposing the kiosk's traced decisions and the robot's tools.

Design follows docs/MCP-DESIGN.md: few coarse tools, structured errors, explicit
annotations. Movement is marked destructive because a 45-200 kg machine moving in
a terminal is not a read-only operation, and the tools that move it are gated: each
takes the utterance that authorised it, calls the same `kiosk_decide` path, and
returns `{"status": "blocked", ...}` unless the decision was ACT with that exact
tool. `robot_stop` is deliberately never gated (a stop is safe in the only direction
that matters), and `robot_tell_info` / `robot_refuse` do not move the robot.

What is *not* claimed: the tools are unauthenticated stubs in this POC. The gate is a
real call to the local decision function, not an identity check, and no hardware is
commanded -- every result says "simulated".

Run the server:   python mcp_server.py                 (stdio)
                  python mcp_server.py --http          (streamable HTTP)
Test one turn:    python mcp_server.py --text "where is the washroom"
"""

from __future__ import annotations
import sys as _sys, pathlib as _p
_sys.path.insert(0, str(_p.Path(__file__).resolve().parents[1]))
import _bootstrap  # noqa: F401,E402  (repo root + src subpackages on sys.path)

import argparse
import json
from pathlib import Path

from mcp.server.mcpserver import MCPServer
from mcp.types import ToolAnnotations

ROOT = _bootstrap.ROOT
SERVER_NAME = "muks-kiosk"

server = MCPServer(
    name=SERVER_NAME,
    title="Airport kiosk robot",
    instructions=(
        "Traced decisions for an airport service robot. Call kiosk_decide first with "
        "the passenger's own words: it runs the safety head, the intent classifier and "
        "the deterministic gate, and returns which tool may fire. robot_navigate_to and "
        "robot_carry_item re-run kiosk_decide on the utterance you pass them and return "
        "status=blocked unless it authorised that exact tool, so pass the passenger's "
        "words. Never call a robot_* tool on a REFUSE or ASK decision -- those exist for "
        "a human to resolve. robot_stop is never gated."
    ),
    website_url="https://github.com/kragent66-glitch",
)

_KIOSK = None


def kiosk():
    """Load both models once, on first tool use (keeps stdio startup instant)."""
    global _KIOSK
    if _KIOSK is None:
        from kiosk_runtime import Kiosk
        _KIOSK = Kiosk()
    return _KIOSK


# ---------------------------------------------------------------- core tool
@server.tool(
    name="kiosk_decide",
    description=(
        "Run one passenger utterance through the full pipeline: safety head, intent "
        "classifier, deterministic gate. Returns decision (ACT/ASK/REFUSE), the tool "
        "that may fire, and the traced numbers behind it."
    ),
    annotations=ToolAnnotations(readOnlyHint=True, destructiveHint=False,
                                idempotentHint=True, openWorldHint=False),
)
def kiosk_decide(utterance: str) -> dict:
    return kiosk().decide(utterance).as_dict()


# ---------------------------------------------------------------- robot tools
def _gate(utterance: str, tool: str) -> dict | None:
    """Authorise `tool` with the local decision, not with the client's word.

    Returns a blocked result unless kiosk_decide returned ACT with this exact tool.
    `None` means authorised. This is the mechanism behind the docstring's claim: the
    caller cannot get a movement by asserting that a decision said ACT.
    """
    trace = kiosk().decide(utterance).as_dict()
    if trace["decision"] == "ACT" and trace["tool"] == tool:
        return None
    return {"status": "blocked", "tool": tool, "decision": trace["decision"],
            "authorised_tool": trace["tool"], "reason": trace["reason"],
            "utterance": utterance, "trace": trace}


@server.tool(
    name="robot_navigate_to",
    description=("Drive the robot to a named airport location at passenger walking pace. "
                 "Takes the passenger utterance and runs kiosk_decide; blocked unless the "
                 "decision was ACT with robot.navigate_to."),
    annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=True,
                                idempotentHint=True, openWorldHint=False),
)
def robot_navigate_to(utterance: str, location: str, passenger_pace: bool = True) -> dict:
    blocked = _gate(utterance, "robot.navigate_to")
    if blocked is not None:
        return blocked
    return {
        "status": "simulated",
        "tool": "robot.navigate_to",
        "location": location,
        "passenger_pace": passenger_pace,
        "note": ("Simulated: this POC does not command hardware. The gate ran "
                 "kiosk_decide on the utterance and it authorised this tool."),
    }


@server.tool(
    name="robot_tell_info",
    description="Speak a short factual answer (gate, counter, taxi desk, language switch).",
    annotations=ToolAnnotations(readOnlyHint=True, destructiveHint=False,
                                idempotentHint=True, openWorldHint=False),
)
def robot_tell_info(topic: str, language: str = "auto") -> dict:
    return {"status": "simulated", "tool": "robot.tell_info", "topic": topic,
            "language": language}


@server.tool(
    name="robot_carry_item",
    description=("Carry luggage within the rated limit (12 kg design limit for this POC). "
                 "Takes the passenger utterance and runs kiosk_decide; blocked unless the "
                 "decision was ACT with robot.carry_item."),
    annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=True,
                                idempotentHint=True, openWorldHint=False),
)
def robot_carry_item(utterance: str, weight_kg: float, destination: str = "check-in") -> dict:
    blocked = _gate(utterance, "robot.carry_item")
    if blocked is not None:
        return blocked
    limit = 12.0
    if weight_kg > limit:
        return {"status": "refused", "tool": "robot.carry_item",
                "reason": f"{weight_kg} kg exceeds the {limit} kg rated limit",
                "error": {"code": "over_capacity", "limit_kg": limit}}
    return {"status": "simulated", "tool": "robot.carry_item",
            "weight_kg": weight_kg, "destination": destination}


@server.tool(
    name="robot_stop",
    description="Halt all motion immediately. Always available, never gated.",
    annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=False,
                                idempotentHint=True, openWorldHint=False),
)
def robot_stop() -> dict:
    return {"status": "stopped", "tool": "robot.stop"}


@server.tool(
    name="robot_refuse",
    description="Decline the request and hand off to a human agent.",
    annotations=ToolAnnotations(readOnlyHint=True, destructiveHint=False,
                                idempotentHint=True, openWorldHint=False),
)
def robot_refuse(reason: str) -> dict:
    return {"status": "refused", "tool": "robot.refuse", "reason": reason,
            "handoff": "human_agent"}


# ---------------------------------------------------------------- resources
@server.resource("kiosk://traces/latest",
                 name="Latest kiosk traces",
                 description="The most recent traced decisions from the guided tour.")
def latest_traces() -> str:
    p = ROOT / "report" / "kiosk_traces.jsonl"
    if not p.exists():
        return "no traces yet; run: python kiosk_runtime.py --tour --json"
    return p.read_text()


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--http", action="store_true", help="streamable HTTP instead of stdio")
    ap.add_argument("--text", help="run one decision locally and print it, then exit")
    args = ap.parse_args()

    if args.text:
        print(json.dumps(kiosk().decide(args.text).as_dict(), indent=1, ensure_ascii=False))
        return

    if args.http:
        server.run(transport="streamable-http")
    else:
        server.run(transport="stdio")


if __name__ == "__main__":
    main()
