# 05 · MCP and the agent surface

Full design document: [`../docs/MCP-DESIGN.md`](../docs/MCP-DESIGN.md) (written before implementation so
the tool surface was a decision, not an accident). This note is the research behind it plus what was
actually built.

## 1. What the spec says (revision 2026-07-28, checked December 2026)

* **Two transports only**: `stdio` for local subprocesses, **Streamable HTTP** for anything networked.
  HTTP+SSE is deprecated; Streamable HTTP may still answer a single request with an SSE stream.
* **MCP went stateless.** No `initialize` handshake — every request carries its protocol version and
  client capabilities in `_meta`. A tool call is `tools/list` + `tools/call`, plus an optional
  `input_required` round trip when the server needs the user.
* **Server primitives**: tools, resources, prompts. **Client primitives** include elicitation. Sampling
  and roots are deprecated.
* A tool is `name` (1–128 chars, unique), `description`, `inputSchema` (JSON Schema 2020-12), optional
  `outputSchema`, and `annotations`: `readOnlyHint`, `destructiveHint`, `idempotentHint`,
  `openWorldHint`. **Clients must treat annotations as untrusted.**

That last line is the one that shapes the whole design: annotations cannot be the enforcement mechanism,
because the client asserts them.

## 2. The tool surface as built

`src/runtime/mcp_server.py`:

| tool | what it does | notes |
|---|---|---|
| `kiosk_decide` | runs one utterance through the full runtime and returns the trace | the only entry point that can produce a decision |
| `robot_navigate_to` | drives to a named facility | the one consequential action; refused unless the gate allowed it |
| `robot_tell_info` | speaks an informational reply | read-only |
| `robot_carry_item` | accepts an item for transport | bounded by payload rules, not just intent |
| `robot_stop` | halts immediately | idempotent, always available, cannot be gated |
| `robot_refuse` | delivers a refusal with its category | the refusal path is a first-class tool, not an error |
| `kiosk://traces/latest` | resource: recent traces with stage timings | an agent gets the same audit view a human does |

Two deliberate choices in that table. `robot_refuse` exists as a **tool** so that refusing is a
first-class outcome an agent can call and narrate, rather than an exception it has to interpret. And
`robot_stop` is ungated — a stop that can be refused is not a stop.

## 3. Enforcement, given untrusted clients

The safety decision is **server-side and ahead of the tool call**: every `robot_*` tool re-checks the
gate rather than trusting a `kiosk_decide` that the client claims to have run. A client that says
"readOnlyHint: true" and then calls `robot_navigate_to` gets the same treatment as one that says
nothing, because the annotation is not read for authorisation at all.

The practical consequence: an agent cannot talk the kiosk into an unsafe action by being articulate,
and it cannot skip the refusal path by simply not calling `kiosk_decide`.

## 4. Transport choice for this project

`stdio` for the demo, because it is one process on one box and `stdio` makes the review easy. The
Streamable HTTP path is the one that would ship to a kiosk fleet, and the design note covers the
`_meta`-per-request shape that replaces the old handshake.

## 5. What is not built

* `input_required` round trips for clarification — the runtime asks in its own reply text instead, which
  is simpler and loses nothing for a single-turn kiosk, but it is not spec-complete for agents.
* `outputSchema` on the tools: results are returned as the trace JSON without a declared schema.
* Resource subscriptions: `kiosk://traces/latest` is read-on-request.
* No auth: it is a local demo, and saying so is better than an `Authorization` header nobody validates.

## 6. Why this exists at all

Because the interesting claim is not "a robot answers questions". It is: **the refusal logic holds up
under a caller that is not a cooperative human.** A human passenger rarely tries to construct a prompt
that gets them through a staff door. An agent might, accidentally, as a side effect of trying to be
helpful. Putting the decision behind MCP is what makes that an engineering question instead of a demo
one.
