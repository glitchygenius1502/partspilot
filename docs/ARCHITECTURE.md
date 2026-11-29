# Architecture

PartsPilot is one engine with three doors: parts shortages (use case 4), dispatch (use case 1) and the lot walk (use case 3). All three become the same things: repair-order lines, parts checks, plans and governed actions. There is no second data model and no second scheduler.

```mermaid
flowchart LR
  subgraph Clients
    O[Office app<br/>Control Tower · Parts Desk · Lot · Network<br/>Impact · Insights · Policies · Audit]
    P[Phone apps<br/>/tech · /lot · /status]
    X[Other agents<br/>MCP]
  end
  subgraph API["FastAPI (127.0.0.1)"]
    R[Routes per seat<br/>signed session token]
    WS[Live WebSocket<br/>deltas]
    V[Voice relay<br/>Gemini Live]
    M[MCP server]
  end
  subgraph Session["One sandbox per session"]
    ARC[MockArc adapter<br/>ARC-shaped events] --> W[(World<br/>event-sourced)]
    W --> H[Handlers + settle loop]
    H --> E[Engines]
    E --> G[Governance<br/>policy · actions · audit chain]
    G --> H
    D[Dispatcher agent] -. listens .-> W
    D --> G
    A[Agent tools<br/>LLM or offline engine] --> G
  end
  O & P --> R & WS & V
  X --> M --> A
  R --> ARC
  V --> A
  W -- deltas --> WS
```

## The world and its events

- **The world.** Each session owns a `World` (`app/sim/world.py`): stores, bays, technicians, repair orders, inventory and reservations, inbound deliveries, transfers, plans, actions, messages, audit, and the lot.
- **How it changes.** Every change arrives as an ARC-shaped `Event` (`app/domain/events.py`) through one path, `MockArc.ingest` → `handlers.ingest`. A real Tekion ARC integration feeds the same path.
- **The settle loop.** Handlers apply the event, then a *settle loop* lets the engines react until nothing new happens:
  - the detector re-evaluates the ROs that changed;
  - the autopilot proposes sourcing, texts and counts;
  - the actions the policy approves run as `ACTION_DECIDED` events.
- **What clients see.** Each ingest publishes one delta (the ROs, risks, actions, messages and notifications that changed) to every subscriber of that session.
- **Version and staleness.** Every event bumps `world.version`. Plans and quotes remember the version they saw, so applying a stale one fails loudly, or is refreshed first: the Dispatcher's cards and walk-in quotes are refreshed.

## Engines (`app/engine/`)

| Engine | What it decides |
|---|---|
| `detector` | Each part on each line at its need time: issued, reserved, inbound (with P50/P80 ETAs), available, or short. Risk level and the dollars at stake. Phantom-stock and stale-count reasons. |
| `sourcing` | Ranked options: own shelf, own inbound, sister store, partner network, vendor, OEM. Each has landed cost, P80 ready time, delay cost and net value. Pay-type rules apply (warranty needs OEM, and so on). |
| `negotiation` | Store-to-store transfers. The supplier store's agent protects its own promises first, counters with what it can spare, and asks its parts manager above a value limit. |
| `optimizer/` | A CP-SAT model over bays, technicians, start times and parts sources together. It weighs labour gross profit, sourcing value, lateness (waiters weigh more), churn and unscheduled work. A greedy fallback, pins for manual moves, a cache keyed by world version, and at most two solves at a time per server. |
| `dispatch` | The dispatcher's judgement, shared by the live agent and the Monte Carlo: when to look again, when a plan is worth using, which moves a customer would notice, and job moves vs backlog fills. |
| `intake` | Walk-in quotes: words to op codes, parts status per line, *least disruption* and *soonest* slots, and a promise time the plan keeps. |
| `lot` | Lot findings in EN/ES/HI to op codes, each car's stage, and finding a car by stock number, VIN or description. |
| `policy`, `actions`, `audit` | Each action is decided by policy (Advise / Assist / Auto, plus rules and the dispatcher's guardrails), executed through events, made undoable where it can be, and recorded in a SHA-256 hash chain. |
| `learning/` | Add-on rates learned with a Beta-binomial from 60 days of history (holdout Brier 0.127 → 0.102), stocking suggestions, aging stock. |

## Agents

- **Parts agent** (`engine/actions.autopilot`). After every event it drafts or runs the sourcing, customer texts and shelf counts the policy allows.
- **Dispatcher agent** (`agent/dispatcher.py`). It subscribes to the session's stream and debounces bursts, then re-plans off the event loop and acts under the store's dispatcher guardrails:
  - internal moves run on their own;
  - anything a customer would notice becomes a card;
  - anything it moves starts at least 10 minutes out, so undo works;
  - it holds while a person reviews a plan, and asks first right after a person changed the schedule.
- **Store agents** (`engine/negotiation`). They answer transfer requests on behalf of their store.
- **The conversational agent** (`agent/`). It has 19 tools, each scoped by role.
  - Gemini models run in a fallback chain. With no model, or with `offline: true`, a deterministic **offline engine** answers the same intents in three languages.
  - Tools that change the shop only return a **card**. A person confirms it by tap, or by voice through the **spoken-confirm gate** (`agent/confirm.py`): an armed item must be read back, then a new spoken utterance from a closed vocabulary must follow, and only then does it run, through the button's own code path.
  - Customer contact details never reach a model: names are scrubbed from tool results.
- **MCP** (`mcp_server.py`). The same tools over Streamable HTTP, behind the session-token verifier and DNS-rebinding protection.

## Voice

- **The browser side.** An AudioWorklet captures 16 kHz PCM; the reply plays at 24 kHz. Push-to-talk, or tap for hands-free, with barge-in.
- **The relay** (`agent/voice.py`). It holds one Gemini Live session per conversation, with session resumption, context compression, idle and length limits, and a global cap.
- **Fallback.** Without Live, the browser's speech recognition feeds the same agent.

## Frontend (`frontend/src/`)

- **Stack.** React 19, TanStack Query, zustand, Tailwind v4, Radix, motion. Types are generated from the backend's OpenAPI (`make gen-api`).
- **Live updates.** One WebSocket per page tree patches the query caches from deltas. A resync refetches everything.
- **Navigation.** Every screen is lazy-loaded. The shell has grouped navigation, ⌘K search (ROs, parts, people, cars), keyboard shortcuts, error boundaries, and a reconnect banner.
- **Guidance.** The **tour** and **story mode** live above every route, so they follow the user across seats. Story mode drives the real API; its narration is pre-recorded with the agent's own voice and checked against each caption.

## The measurement (`app/sim/headless.py`, `montecarlo.py`)

- **The day.** A headless day plays a generated service day minute by minute. Its people (customers, parts counter, suppliers) are driven by seeded randomness.
- **Two policies.** *Reactive* is how dealers work today: the problem is found at the pick, someone phones round, and the job is pushed. *Copilot* is PartsPilot in Auto, using the same dispatch logic as the live agent.
- **The Monte Carlo.** It plays 100 seeds both ways and reports paired differences with confidence intervals. A test pins seed 1000, so engine changes can't shift the results unnoticed.

## Security model

- **Binds.** Loopback by default. The container's port is published on the host's loopback only.
- **Sessions.** A token is HS256-signed with the session id, persona, role and store. Every route checks the seat's role and store; the WebSocket and MCP check the same token.
- **Open by design.** The landing page, health, personas, and the aggregate public summary.
- **Hardening.** Headers on every response, an enforcing CSP on the packaged app, a rate limit on session creation, and isolated sandboxes. See [HARDENING.md](HARDENING.md).
