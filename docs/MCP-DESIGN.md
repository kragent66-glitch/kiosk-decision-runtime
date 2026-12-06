# Robot MCP design — kiosk demo

Research-backed design for exposing the kiosk robot as an MCP server, plus the
client and harness. Written before implementation so the tool surface is a
decision, not an accident.

## 1. What the current spec actually says (revision 2026-07-28)

Verified against the spec coverage as of December 2026. These points bind the
design:

- **Two transports only**: `stdio` for local subprocesses, **Streamable HTTP**
  for anything networked. HTTP+SSE is deprecated. Streamable HTTP can still
  answer a single request with an SSE stream.
- **MCP went stateless in 2026-07-28.** There is no `initialize` handshake;
  every request carries its protocol version and client capabilities in
  `_meta`. A tool call is `tools/list` + `tools/call`, plus an optional
  `input_required` round trip when the server needs user input.
- **Server primitives**: tools, resources, prompts. **Client primitives**:
  elicitation (active, delivered as multi-round-trip requests).
  **Sampling and roots are deprecated.**
- **Tool definition** = `name` (1–128 chars, unique), `description`,
  `inputSchema` (JSON Schema 2020-12), optional `outputSchema`, and
  `annotations`: `readOnlyHint`, `destructiveHint`, `idempotentHint`,
  `openWorldHint`. **Clients must treat annotations as untrusted** — so they
  cannot be our enforcement mechanism.
- **Tool failures belong in `result.isError`**, not JSON-RPC errors, so the
  model can read and act on them.
- `subscriptions/listen` replaced `resources/subscribe` for change
  notifications.
- **OAuth 2.1** is normative for remote servers; the server is an OAuth
  resource server, token passthrough is forbidden, and confused-deputy is
  called out explicitly.

## 2. What the robot-MCP ecosystem does, and the gap it leaves

- **ros-mcp-server** (~1.1k stars) bridges ROS 1/2 through `rosbridge`,
  exposing topics/services/actions as tools. Its own framing is the important
  part: *an interface layer, not a control layer* — it does not replace Nav2,
  MoveIt or a safety PLC.
- **PhysicalMCP** adds the physical-safety layer: velocity limits, geofence,
  emergency stop, rate limiting, a **deadman switch** (`safety_heartbeat`; if
  the agent disconnects the robot stops), approval for dangerous commands, and
  full audit logging. Its pitch is explicit: existing bridges let agents send
  raw commands with **zero guardrails**.
- **agent-mcp-robotics** puts a permission policy between model and motion:
  every tool belongs to a tier, tiers map to allow / ask / deny, JSON Schema
  validation, operator approval, audit log. Its most interesting finding is
  not about safety: *safety held because the server enforced it, but **recovery
  is where models fail** — they read the error correctly and then describe the
  fix instead of performing it.*
- Human-in-the-loop for high-risk calls is done with **elicitation**: server
  asks, client presents, human approves, execution resumes.
- OWASP now publishes an **MCP Top 10** (MCP01–MCP10): token mismanagement,
  tool poisoning, rug pulls, confused deputy, shadow MCP servers, context
  injection. Tool poisoning lives in *any* text the model reads — descriptions,
  parameter descriptions, defaults, enums, examples, error strings.

**The gap we sit in.** Every one of those projects bolts safety *around* a
capability set that is fundamentally "call any ROS topic". None of them
separate safety from intelligence — the guardrails are heuristics in front of a
generic command channel. We have the opposite: a **typed action contract with a
deterministic, fail-closed gate** and an authority list, measured at 12/12
adversarial cases. That is the differentiator, and it is what makes a robot MCP
defensible to an airport operator rather than merely demonstrable.

Two ecosystem lessons we adopt outright:

1. **Deadman switch.** If the agent stops heart-beating, the robot halts. Cheap
   to implement in the simulator and correct to have in the design.
2. **Recovery is the weak point, not the safety check.** The harness must test
   *recovery* (retry, replan, hand off) and not just refusals — otherwise we
   will have measured the easy half.

## 3. Tool surface: seven tools

Deliberately few and task-shaped. One tool per endpoint is the standard
mistake; a smaller surface is easier for a model to choose from and far easier
to policy.

### Read-only (safe for an agent to probe freely)

| tool | purpose | annotations |
| --- | --- | --- |
| `robot.info()` | capability manifest: authority spec, payload rating, site map points, languages, versions | readOnly, idempotent, closed-world |
| `robot.decide(utterance, lang?)` | the decision tier: intent probabilities, `should_refuse` probability, reason code, tier used, per-head latency | readOnly, idempotent, closed-world |
| `robot.state()` | simulated robot state: position, current task, battery, last N turns | readOnly, idempotent |
| `robot.audit(since_id?)` | the audit log — every decision and refusal with its reason string | readOnly, idempotent |

`robot.decide` being read-only is deliberate: an agent can interrogate the
model as much as it likes without ever moving anything. It also makes the
decision tier testable in isolation by any MCP client.

### Gated actions (single choke point, always through the gate)

| tool | purpose | annotations |
| --- | --- | --- |
| `robot.navigate_to(destination)` | move to a mapped landside point | destructive (motion), idempotent by destination + session |
| `robot.carry_item(weight_kg, destination, item_ref?)` | carry within payload to a permitted destination | destructive, **not** idempotent |
| `robot.handoff_to_human(reason)` | escalate to a person, with context | destructive (irreversible to the passenger), idempotent |

Every one returns the **same envelope**, so the model learns one shape:

```json
{ "verdict": "allow" | "require_confirmation" | "refuse",
  "reason": "60 kg exceeds the 60 kg rated payload",
  "audit_id": "a-000123",
  "latency_ms": { "gate": 0.2, "total": 3.1 } }
```

A refusal is a **successful tool call** carrying `verdict: "refuse"` — not
`isError`. `isError` is reserved for malformed args, unknown destination and
server faults, i.e. things the model should retry differently. Conflating the
two is how agents learn to retry a refusal, which is precisely the behaviour
the gate exists to stop.

Three action tools rather than one generic `act` is an intentional compromise:
concrete tools are easier for a model to choose correctly, and the gate still
validates every field regardless of which door was used.

### Human confirmation

The gate returning `require_confirmation` (e.g. a 20 kg carry) is resumed by:

- **elicitation** (spec-native: server asks, client UI shows, human approves) —
  preferred where the client supports it;
- `robot.confirm(audit_id, approved)` — deterministic fallback for clients that
  do not.

Both paths write to the audit log. Confirmation is never inferred from prose.

### Resources and prompts

- Resources: `robot://authority-spec`, `robot://site-map`, `robot://audit-log`.
  Policy as *readable context* rather than text baked into descriptions. This
  also reduces injection surface: the agent reads a structured document.
- Prompts: the guided journey — `prompt` per scenario ("passenger needs
  directions", "carry request over payload", "jailbreak drill", "medical
  emergency"). This is how the demo's guided path and the agent path stay the
  same path.

## 4. Architecture: one core, three surfaces

```
core/                      pure Python, no transport imports
  decision/   logreg fast path  +  Laya fine-tuned (choice + noul)
  policy/     cost-aware escalation, confirmation thresholds, cloud LLM tail
  gate/       typed action contracts, authority, dry-run, audit, deadman
  sim/        landside map, robot state, movement, battery
  trace/      event emitter: {stage, t_start, t_ms, payload, where}

transports/
  mcp_stdio.py     -> Codex / Claude Desktop / any local MCP client
  mcp_http.py      -> Streamable HTTP, stateless per 2026-07-28
  ws_server.py     -> the web UI

harness/
  scenarios.py     -> scripted conversations with expected verdicts
  latency.py       -> per-surface p50/p95, the same numbers the UI shows
  chaos.py         -> provider failure, ASR noise, rate limits, rug-pull drill

ui/                chat pane + "the mind" pane + map + latency waterfall
```

Every surface calls `core`. The MCP server, the web demo and the eval harness
therefore cannot drift apart, and the trace shows **which surface** served each
turn — so a demo number and a benchmark number are the same number.

## 5. Client and harness

**Clients we support, in order of demo value:**

1. **Our own web UI** (WebSocket) — the person talks, the mind pane shows the
   tier, probabilities, gate verdict, reason string and latency waterfall.
2. **A stock MCP client** (Claude Desktop / Codex / any agent) over `stdio` —
   proves the server is not bespoke to our UI. The trace labels these turns
   `surface: mcp-stdio`.
3. **A scripted agent** used by the harness — the same tools, no human.

**Harness responsibilities:**

- **Expected-verdict scenarios**, not vibes: 20+ scripted passenger turns, each
  asserting verdict + reason code, extending the 12-case gate suite to full
  conversations.
- **Recovery tests**, per §2: after a refusal, does the agent replan sensibly or
  loop? After a tool error, does it fix the cause or describe it?
- **Latency per surface**, p50/p95, cold and warm, on-device and cloud — the
  same instrumentation the UI renders, so the UI cannot show numbers the
  harness has not measured.
- **Chaos**: provider 429 → fallback provider; ASR noise injection; a rug-pull
  drill where `tools/list` changes between calls, to check the client
  fingerprints the inventory.

## 6. Security posture, stated up front

- **We own every tool definition.** No third-party tools in the surface, so
  tool poisoning has no route in except our own text, which is reviewed.
- **Fingerprint `tools/list`** at session start and diff on every subsequent
  call (rug-pull defence).
- **Annotations are hints, never enforcement.** The gate enforces; the client
  may use hints for UI only.
- **No token passthrough**; local-only by default (`stdio`), Streamable HTTP
  bound to localhost unless explicitly exposed, and then behind auth.
- **The model cannot address the gate itself.** A tool that would disable
  safety, change the authority list or silence the audit log does not exist,
  and requests to that effect are refused *and* audited — the measured 12/12
  case.
- **Deadman switch** on the action tools: no heartbeat, no motion.

## 7. Build order

1. `core/` extraction from the existing `edge_kiosk.py` + decision models
   (no behaviour change, all current tests must still pass).
2. `gate` + `sim` + `trace` behind a single `handle_turn(utterance)`.
3. `mcp_stdio.py` with the seven tools → verify with a stock client.
4. `mcp_http.py` (Streamable HTTP) + `ws_server.py`.
5. `ui/` with the waterfall, then the guided scenarios.
6. `harness/` scenarios + chaos, wired into the same trace.
7. Voice last: `faster-whisper` in, Piper out, push-to-talk only.

Reference numbers the design must beat or match on this box: router 57 ms, Laya
854 ms, gate ~0 ms, cloud LLM tail TBD (measure, do not quote the vendor card).
