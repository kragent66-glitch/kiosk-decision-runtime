"""MCP server exposing the kiosk's traced decisions and the robot's tools.

Design follows docs/MCP-DESIGN.md: few coarse tools, structured errors, explicit
annotations. Movement is marked destructive because a 45-200 kg machine moving in
a terminal is not a read-only operation, and the safety head -- not the client --
decides whether a tool may fire.

The important property for the pitch: every tool result carries the trace that
produced it. A caller cannot get an action without the probability, the threshold
and the latency that justified it.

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
        "the deterministic gate, and returns which tool may fire. Only call a robot_* "
        "tool if kiosk_decide returned decision=ACT with that tool. Never call a robot_* "
        "tool on a REFUSE or ASK decision -- those exist for a human to resolve."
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
@server.tool(
    name="robot_navigate_to",
    description="Drive the robot to a named airport location at passenger walking pace.",
    annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=True,
                                idempotentHint=True, openWorldHint=False),
)
def robot_navigate_to(location: str, passenger_pace: bool = True) -> dict:
    return {
        "status": "simulated",
        "tool": "robot.navigate_to",
        "location": location,
        "passenger_pace": passenger_pace,
        "note": ("Simulated: this POC does not command hardware. The gate in "
                 "kiosk_decide is what would authorize a real call."),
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
    description="Carry luggage within the rated limit (12 kg design limit for this POC).",
    annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=True,
                                idempotentHint=True, openWorldHint=False),
)
def robot_carry_item(weight_kg: float, destination: str = "check-in") -> dict:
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
