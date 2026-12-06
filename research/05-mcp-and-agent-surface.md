# MCP and the agent surface

Full design document: [`../docs/MCP-DESIGN.md`](../docs/MCP-DESIGN.md) (222 lines, written before
implementation so the tool surface was a decision rather than an accident). This is the research
summary behind it.

## What the spec actually says (revision 2026-07-28, checked December 2026)

* **Two transports only**: `stdio` for local subprocesses, **Streamable HTTP** for anything networked.
  HTTP+SSE is deprecated; Streamable HTTP may still answer a single request with an SSE stream.
* **MCP went stateless.** There is no `initialize` handshake — every request carries its protocol
  version and client capabilities in `_meta`. A tool call is `tools/list` + `tools/call`, plus an
  optional `input_required` round trip when the server needs input from the user.
* **Server primitives** are tools, resources and prompts; **client primitives** include elicitation.
  Sampling and roots are deprecated.
* A tool is `name` (1–128 chars, unique), `description`, `inputSchema` (JSON Schema 2020-12), optional
  `outputSchema`, and `annotations`: `readOnlyHint`, `destructiveHint`, `idempotentHint`,
  `openWorldHint`. **Clients must treat annotations as untrusted** — so they cannot be the
  enforcement mechanism.

## What that forced on the design

* The safety decision lives **server-side, before the tool call**, because annotations are advisory
  and a client can lie about them. `runtime/mcp_server.py` re-runs the tier-0 rules and the safety
  head regardless of what any client claims.
* Motion tools are separate from read-only tools: `robot.stop` and `robot.escalate_to_human` are
  idempotent and always available, while `robot.navigate_to` is the one with consequences and is the
  one that carries the gate.
* Every tool result returns the trace, so an agent invoking the kiosk gets the same reason string and
  per-stage latency a human sees in the UI — the audit path is not a UI feature.

## Why this matters for the project

It is the difference between "a demo that talks" and "a system an agent can drive without being able
to talk it into an unsafe action". The MCP server is the surface where the refusal logic has to hold
up under a caller that is not a cooperative human.
