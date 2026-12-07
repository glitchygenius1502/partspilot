# PartsPilot: Prototype Implementation Plan

**Team Twix · Tek-Qubit: Women of Impact (Edition 2) · Theme 1, Use Case 4: Service Parts Shortage Resolver Agent**

> **Note:** this is the original build plan, written in US dollars and miles. The product is now priced for the Indian market (rupees, km, Indian labour rates and MRPs); the current, measured numbers are in the [README](../README.md) and [PARTSPILOT_EXPLAINED.md](PARTSPILOT_EXPLAINED.md).

> Status: v2, agreed scope. **Goal: a complete, finished, working product. No feature cut for time.** Each feature has an ID (`F##`) so tasks, commits and the demo script can point back to it.
>
> v2 changes: Gemini is the LLM and voice provider (§2.1, §6, §7); new frontend design system and quality bar (§8A); build order replaces the time-boxed plan (§12); open decisions resolved (§17).
> v3 (2026-11-30): the finished-product plan (use cases 1 and 3 joining the core, onboarding, story mode, M10 hardening) is in [FINISHED_PRODUCT_PLAN.md](FINISHED_PRODUCT_PLAN.md).

---

## 0. What the prototype must prove

The judges need to see five things work live, end to end, in about 3 minutes:

1. **Detect.** An RO gets flagged *before* it stalls (at booking or write-up). It also catches the literal problem statement case: an RO that stalls mid-repair.
2. **Source.** Sister-store and vendor stock is checked automatically and ranked by **real business impact**, not just part price.
3. **Re-sequence.** A new schedule is produced so the bay doesn't sit idle, and it's visibly better than doing nothing.
4. **Act, with control.** A manager approves the plan in one action, by voice or click. The system executes it and logs everything.
5. **Impact.** Dollars and idle bay-hours recovered, *computed by simulation* rather than assumed.

Non-negotiables:
- **The demo can't fail.** The core loop works with no LLM, no network and no microphone. AI improves the experience, but the demo never depends on it.
- **The LLM never makes up a number.** Every ETA, cost, schedule and dollar figure comes from deterministic engines. The LLM orchestrates, explains, converses and writes messages.
- **Built to drop into ARC.** The data layer sits behind an adapter shaped like ARC's entities and event stream. Our simulator feeds the same ingestion path a real ARC integration would.

---

## 1. Feature catalog (final scope)

Priority sets **build order only**: **P0** = core loop, built first · **P1** = differentiators · **P2** = finishing layer.

**Target: every feature below ships (P0 + P1 + P2).** Nothing is a stretch goal.

### A. Data and integration
| ID | Feature | P |
|---|---|---|
| F01 | ARC-like domain model and **synthetic world generator**: dealer group "Summit Auto Group" with 3 stores (Downtown = main, Northgate, Westside), 12 bays at main, 8 techs, ~40 op codes, ~300 part numbers including supersessions, 4 vendors, 90 days of RO history (~50k ROs) for the ML models | P0 |
| F02 | **Event ingestion API** shaped like an ARC event stream (`POST /events`). The simulator publishes through it | P0 |
| F03 | `ArcDataSource` adapter interface (`MockArc` now; Tekion APIs later) | P0 |
| F04 | Network visibility policy per store: private / group / network. Stores share only stock beyond their own reserved and safety levels, and never customer data | P1 |
| F05 | **Per-session sandbox worlds**, so several judges can use the deployed link at the same time without interfering | P0 |

### B. Detect (shift-left plus stall handling)
| ID | Feature | P |
|---|---|---|
| F10 | Op code → parts list (BOM) → VIN fitment resolver (make/model/year/engine → exact part numbers) | P0 |
| F11 | **Available-to-promise (ATP) ledger**: on-hand − reserved + inbound(ETA), projected over time. Parts are **reserved at booking** | P0 |
| F12 | **Shortage Radar** with checks at booking, at write-up, and continuously on open ROs. Red/amber/green plus a plain-language reason ("pads used by RO #4452 at 7:40; vendor truck 14:00") | P0 |
| F13 | **Stall handler**: a tech adds a line mid-repair (e.g., leaking water pump), the part is missing, the RO switches to `WAITING_ON_PARTS`, and the agent starts working on it | P0 |
| F14 | Stock confidence / phantom-stock risk (days since last cycle count, past adjustment rate). A low score creates a **verify-pick** task | P1 |
| F15 | **Add-on work likelihood model** (ML, trained on generated history): P(rotors \| brake inspection, 45K mi, 6 yrs). Feeds soft risk and pre-staging | P1 |
| F16 | Vendor ETA reliability model: per-vendor lateness distribution, planned at P80 arrival | P1 |
| F17 | Next-day **pre-pull / staging list** that reserves parts for tomorrow's appointments | P1 |

### C. Source
| ID | Feature | P |
|---|---|---|
| F20 | Multi-tier candidate search: own shelf → already on order → sister stores → opt-in network → local aftermarket vendor → OEM (order cut-offs, delivery runs, emergency surcharge) | P0 |
| F21 | **Equivalents**: supersession chains plus OEM / aftermarket / remanufactured options, with policy (warranty RO = OEM only; customer-pay can be offered aftermarket) | P1 |
| F22 | **Cost-of-delay ranking**: each option is scored by its *actual schedule consequence* from a solver what-if, not by price alone ("vendor is $12 cheaper but costs 2.5 idle bay-hours") | P0 |
| F23 | **Store-agent negotiation (agent-to-agent)**: the requesting store's agent sends a request; the supplying store's agent checks its *own* upcoming demand, then accepts, counter-offers or declines; human approval at the supplier when its policy requires it | P1 |
| F24 | Logistics: runner/courier ETA (prep + drive time) **(P1)**; trip consolidation with miles and CO₂ saved **(P2)** | P1/P2 |
| F25 | Backorder playbook: national backorder → alternates, partial work now, loaner + reschedule | P1 |

### D. Optimize (re-sequence)
| ID | Feature | P |
|---|---|---|
| F30 | **Joint CP-SAT model** (OR-Tools) that chooses part source, tech, bay and start time together | P0 |
| F31 | Constraints: skills and certifications (EV, alignment, A/B/C level), bay equipment, shifts and breaks, **immobile vehicles pinned to their lift**, promise times, waiters vs. drop-offs, loaner availability | P0 |
| F32 | **Minimal-churn re-planning**: penalize unnecessary moves; plan diff ("3 changes") | P0 |
| F33 | **Flex backlog fill**: used-car reconditioning, PDI and internal ROs fill idle gaps (a real dealer practice) | P1 |
| F34 | Greedy fallback plus a solve-time guard (2 s limit, best solution so far) | P0 |
| F35 | What-if engine: force a choice ("wait for the vendor") → re-solve → show the dollar and time difference | P1 |

### E. Act and govern
| ID | Feature | P |
|---|---|---|
| F40 | Action cards: approve / modify / reject, with "why" and alternatives | P0 |
| F41 | Execution through the adapter: transfer request, vendor PO, schedule commit, customer message | P0 |
| F42 | Autonomy tiers: **Advise** (P0) and full **Advise/Assist/Auto** policy engine with rules editor (spend ≤ $X, ≤ N miles, never customer-facing without approval) (P1) | P0/P1 |
| F43 | **Tamper-evident audit log** (hash-chained entries: who/what/why/data snapshot) plus undo for reversible actions | P1 |
| F44 | Notifications center (in-app) | P1 |

### F. Agent (AI core)
| ID | Feature | P |
|---|---|---|
| F50 | PartsPilot agent: Gemini function-calling loop over engine tools, streaming | P0 |
| F51 | **Ask PartsPilot** chat with an **agent trace panel** (which tools ran, inputs and outputs, timing) | P0 |
| F52 | Guarded actions: the LLM can only *propose*; the policy engine decides; humans confirm | P0 |
| F53 | PII minimization: names and phone numbers never go to the LLM (IDs only; templates fill in contact data on the server) | P1 |
| F54 | **Deterministic fallback mode** (no LLM): template explanations plus a rule-based intent parser | P0 |
| F55 | Proactive briefings: a morning brief ("4 ROs at risk today, 3 already fixed") and an end-of-day summary | P1 |
| F56 | **Vision**: a tech photographs a failed part or part label → identify op code and part → start the stall flow | P2 |
| F57 | Answers in the user's language (English / Spanish / Hindi) | P1 |
| F58 | **MCP server** exposing PartsPilot tools so any agent platform (including T1) can call them | P2 |

### G. Voice
| ID | Feature | P |
|---|---|---|
| F60 | Push-to-talk (mic button or hold `Space`): live transcript, streamed spoken reply, **barge-in** (stops speaking when the user talks) | P1 |
| F61 | Voice navigation and queries: "show Bay 3", "what's at risk today?", "open Northgate stock for brake pads" | P1 |
| F62 | **Voice-confirmed actions**: the agent reads the action back ("Transfer 1 pad set from Northgate, ready 10:30, $0. Confirm?"), the user says "confirm", and the role is checked | P1 |
| F63 | **Technician hands-free stall report** from the bay: "RO 4460, water pump leaking, need pump and coolant" → line added → full flow runs | P1 |
| F64 | Spoken proactive alerts (toggle): "Heads up: the 11 AM brake job is at risk" | P2 |
| F65 | Server-side speech-to-text fallback (faster-whisper) for browsers without the Web Speech API, plus neural text-to-speech (Piper) | P2 |
| F66 | Multilingual voice: en-US, es-US (common for US techs), hi-IN | P1 |

### H. Experience (one screen per persona)
| ID | Feature | P |
|---|---|---|
| F70 | **Control Tower** (Service Manager): KPI strip, bay timeline, Radar, action inbox, agent feed, sim controls | P0 |
| F71 | **Live bay timeline (Gantt)**: bays × time, now-line, red idle gaps, animated before→after plan diff | P0 |
| F72 | RO detail drawer: lines, parts with ATP status, risk explanation, sourcing comparison with a mini timeline per option | P0 |
| F73 | **Parts Desk** (Parts Manager, any store): incoming network requests (negotiation), outgoing orders, verify-picks, pre-pull list, stocking suggestions | P1 |
| F74 | **Technician mobile web app (PWA)**: my queue, start/finish job, report an issue by voice or photo, **scan a part barcode** to confirm the pick, language switch | P1 |
| F75 | **Customer status page** (opened from an SMS link) plus an in-app SMS simulator: delay reason, choice of wait / loaner / reschedule → schedule updates | P1 |
| F76 | Network map (Leaflet/OSM): stores, stock of the selected part, live transfer routes | P1 |
| F77 | Real SMS via Twilio trial (behind a feature flag) | P2 |
| F78 | Accessibility (WCAG AA, keyboard-first, screen reader labels, status shown with icon + color, not color alone), dark/light theme, responsive layout | P1 |
| F79 | UI translated (en/es/hi): Technician app **P1**, rest of the UI **P2** | P1/P2 |
| F96 | **Product landing page** (`/`) for judges: story, live mini-demo, architecture, "Launch demo" into the persona picker | P1 |
| F97 | **Drag-to-reschedule** on the bay timeline: a manual override that the solver checks (shows constraint violations, then re-plans around the pinned choice) | P1 |
| F98 | **⌘K command palette** + keyboard shortcuts (`?` shows the list): jump to RO, run actions, switch store or persona | P1 |

### I. Simulation, impact and learning
| ID | Feature | P |
|---|---|---|
| F80 | Discrete-event **simulation clock**: play / pause / speed (1×–120×) / step / jump-to-time | P0 |
| F81 | **Disruption injector**: vendor ETA slip, no-show, walk-in, tech out sick, phantom stock found at pick, inspection add-on, OEM backorder, customer reply | P0 |
| F82 | **Reactive baseline policy** (how dealers work today) running on the same seeded events | P0 |
| F83 | Impact dashboard: today, *with vs. without* PartsPilot | P0 |
| F84 | **Monte Carlo**: 100 seeded days per policy → distributions and 95% confidence intervals for idle hours, dollars and promises kept | P1 |
| F85 | Analytics: shortage heatmap (part × day), fill rate by source, time-to-source, top shortage parts | P1 |
| F86 | **Learning loop**: stock-level suggestions from shortage history; move aging stock between stores before it's too old to return to the OEM | P1 |

### J. Quality and delivery
| ID | Feature | P |
|---|---|---|
| F90 | Tests: unit tests, **property-based solver checks**, golden-scenario regression | P0 |
| F91 | **Agent eval suite**: ~60 utterances (text and voice transcripts, 3 languages) → expected tool calls; accuracy reported in the README and deck | P1 |
| F92 | CI on GitHub Actions: ruff, mypy, pytest, eslint, tsc, vitest | P0 |
| F93 | Deployed demo: Docker, demo logins per persona, rate limits on AI endpoints, per-session worlds | P0 |
| F94 | **Scripted demo mode** (deterministic seed) plus a Playwright run of the demo script (regression test and backup recording) | P1 |
| F95 | Docs: README, architecture, OpenAPI, demo script, judge FAQ, deck v2, demo video | P0 |

---

## 2. Architecture

```
┌──────────────────────────── Frontend (React + TS + Vite) ───────────────────────────┐
│ Control Tower │ Parts Desk │ Tech PWA │ Customer Page │ Network Map │ Impact │ Audit │
│ Bay timeline · Radar · Action cards · Ask PartsPilot (chat + voice) · Agent trace    │
│ Voice: mic PCM ⇄ /ws/voice (Gemini Live relay) · fallback: Web Speech STT/TTS        │
└───────────────▲───────────────────────────────────────────┬──────────────────────────┘
                │ WebSocket (world events, plan updates,    │ REST (queries, actions)
                │ agent token stream)                       ▼
┌──────────────────────────────── Backend (FastAPI, Python 3.12) ─────────────────────┐
│ api/ ── auth (demo JWT, RBAC) · rate limits · session → World                        │
│                                                                                     │
│ Ingestion ◄── POST /events (ARC-shaped) ◄── Simulator (clock + disruption injector)  │
│     │                                                                               │
│     ▼                                                                               │
│ World state (per session) ── ArcDataSource adapter (MockArc | future Tekion APIs)    │
│     │                                                                               │
│     ├─► Detector: BOM/fitment · ATP ledger · stock confidence · add-on ML · ETA ML   │
│     ├─► Sourcing: candidates · equivalents · logistics · store-agent negotiation     │
│     ├─► Optimizer: joint CP-SAT (source × tech × bay × time) · greedy fallback        │
│     ├─► Policy engine (autonomy tiers, guardrails) ─► Executor ─► Audit (hash chain) │
│     └─► Comms: templates (en/es/hi) · SMS simulator | Twilio                         │
│                                                                                     │
│ Agent: Gemini function-calling loop · Gemini Live voice relay · tools = engine fns  │
│        PII filter · trace store · deterministic fallback · MCP server exposes tools │
│ Analytics: KPIs · Monte Carlo runner · learning loop (stocking suggestions)          │
└─────────────────────────────────────────────────────────────────────────────────────┘
Storage: in-memory per-session World + SQLite (seed data, history, audit). Models: joblib artifacts.
```

### 2.1 Stack (each choice and why)
| Layer | Choice | Why |
|---|---|---|
| Frontend | React 18 + TypeScript + Vite, Tailwind, shadcn/ui, TanStack Query, Zustand, Framer Motion | Looks like a real product; animated plan diffs; fast to build |
| Bay timeline | **Custom SVG/DOM component** (not a library) | Full control over idle-gap highlighting and before→after animation, which is the visual centerpiece |
| Charts | Recharts (or ECharts for the heatmap) | Covers distributions, heatmaps, KPI sparklines |
| Map | MapLibre GL (react-map-gl) + OpenFreeMap vector tiles with a custom style | Free, no key; vector styling matches our theme (raster tiles look stock) |
| PWA, barcodes | vite-plugin-pwa, `BarcodeDetector` with `@zxing/browser` fallback | Tech app installs on a phone; scan to confirm a pick |
| i18n | i18next | en/es/hi |
| Backend | FastAPI, Pydantic v2, uvicorn, WebSockets | Async; typed; OpenAPI docs generated for free (part of the integration story) |
| Optimization | **Google OR-Tools CP-SAT** | Industrial-strength scheduling solver; free; solves this size in <1 s |
| ML | scikit-learn (HistGradientBoosting), SciPy (ETA distributions), joblib | Explainable, trains in seconds, honest about synthetic training data |
| LLM | **Gemini via Google's `google-genai` Python SDK**, function calling, our own tool loop. Agent model `gemini-4-hydrogen` (Google's recommendation for fast agentic work); model IDs set by env var. A provider interface keeps Claude/others pluggable | Function calling, vision, multilingual. We host the loop because the tools read and write in-process session state and approvals must go through *our* policy engine |
| Voice | **Gemini Live API** (`gemini-3.8-live`): native speech in and out, function calling during the conversation, barge-in, 70 languages. **Relayed through our backend WebSocket**, so the API key never reaches the browser and tools run in-process. Web Speech API is the fallback (no key or quota left); faster-whisper as a further server-side fallback (P2) | Natural, low-latency voice agent that can *act* while speaking, rather than speech-to-text bolted onto a chatbot |
| Storage | SQLite (SQLModel) + in-memory World per session | Zero-ops; deterministic resets |
| Quality | pytest + hypothesis, ruff, mypy, vitest, Playwright, GitHub Actions | Credible engineering |
| Deploy | Docker Compose locally; frontend on Vercel, backend on Render/Fly (one always-on instance) | One-command local run; public link for judges |

---

## 3. Domain model

| Entity | Key fields |
|---|---|
| `DealerGroup`, `Store` | id, name, lat/lng, network_visibility, policies |
| `Bay` | id, store, type (`general`, `express`, `alignment`, `ev_hv`), equipment[], open hours |
| `Technician` | id, store, level (A/B/C), certs[] (EV, alignment, diesel), efficiency (e.g., 1.10), shift, breaks, home bay, language |
| `Vehicle` | VIN, year/make/model/engine/trim (decoded), mileage, drivable |
| `Customer` | id, first name (others stay server-side only), contact pref, language, waiter/drop-off, loaner eligible |
| `OpCode` | code, description, flat-rate hours, required skills, required bay type, BOM template (part class, qty), add-on correlations |
| `Part` | part_no, part class, fitment[], supersedes / superseded_by, type (OEM/aftermarket/reman), cost, list price, warranty-eligible |
| `InventoryLot` | store, part_no, bin, on_hand, last_cycle_count, adjustment_rate → confidence |
| `Reservation` | part_no, qty, RO/appointment, store, need_by |
| `Inbound` | source (vendor/transfer), part_no, qty, eta_p50, eta_p80, status |
| `Vendor` | id, type (OEM / local aftermarket), cut-offs, delivery runs, on-time distribution, emergency surcharge |
| `Appointment` → `RepairOrder` | id, customer, vehicle, lines[] (op code, parts, status), promise time, waiter, warranty/customer-pay/internal, status (`SCHEDULED`, `IN_PROGRESS`, `WAITING_ON_PARTS`, `DONE`), pinned (immobile on lift) |
| `Plan` | version, assignments (RO → tech, bay, start, end), chosen sources, objective breakdown, diff vs. previous |
| `Action` | type (`TRANSFER_REQUEST`, `VENDOR_PO`, `SCHEDULE_COMMIT`, `CUSTOMER_MSG`, `VERIFY_PICK`), payload, policy decision, status, approver |
| `AuditEntry` | ts, actor (agent/user/system), action, rationale, inputs snapshot hash, prev_hash, hash |
| `Event` | ARC-shaped envelope: `{type, store_id, ts, payload, source}` |

Event types: `APPOINTMENT_BOOKED`, `VEHICLE_ARRIVED`, `RO_OPENED`, `RO_LINE_ADDED`, `PART_PICKED`, `PICK_SHORT` (phantom), `PART_RECEIVED`, `VENDOR_ETA_CHANGED`, `TECH_UNAVAILABLE`, `WALK_IN`, `NO_SHOW`, `JOB_STARTED`, `JOB_COMPLETED`, `CUSTOMER_REPLIED`, `TRANSFER_DISPATCHED`, `TRANSFER_ARRIVED`, `BACKORDER_NOTICE`.

---

## 4. Synthetic world (realism makes or breaks the demo)

- **Main store:** 12 bays = 8 general lifts, 2 express lanes, 1 alignment rack, 1 EV/high-voltage bay.
- **Techs:** 8. 2 A-level (one EV-certified), 3 B-level (one alignment), 3 C-level (express/maintenance). Efficiency 0.9–1.2. Shifts 7:30–17:30 with staggered lunches.
- **Op codes:** ~40 with realistic flat-rate hours: oil service 0.5 h, front pads + rotors 1.8 h, water pump 3.2 h, alignment 1.0 h (alignment rack), EV coolant service 1.5 h (EV bay, EV-certified), battery replacement 0.4 h, struts 2.5 h, etc.
- **Parts:** ~300 part numbers across ~35 part classes with fitment by vehicle. 10% have supersession chains; 30% have aftermarket equivalents; selected classes (alternator, starter, brake caliper) have remanufactured options.
- **Vendors:** OEM (stock order cut-off 14:00 → next day 07:00; emergency order +$35, same-day 16:00), local aftermarket (runs at 10:00 / 13:00 / 16:00, ~90 min), a second aftermarket vendor (cheaper, less reliable). Lateness is lognormal per vendor.
- **Stores:** Northgate 8 miles away, Westside 14 miles away, each with its own stock, appointments and policies.
- **Demo day:** ~28 jobs at the main store (5 waiters), 3 walk-ins arriving via events, 6 flex jobs (used-car reconditioning / PDI), loaner fleet of 4.
- **History:** 90 days / ~50k ROs generated from explicit rules plus noise (add-on likelihood rises with mileage and age; brake inspection → rotors ~55% past 40K miles). Used to train F15/F16 and drive F85/F86. **We say openly that it's synthetic** and that the generating rules are documented.
- **Determinism:** every scenario is a seed plus a scenario file (`scenarios/demo_day.yaml`) listing scripted events and times. Same seed, same day.

---

## 5. Core engines

### 5.1 Detector (F10–F17)
1. **Required parts** = Σ over lines: BOM(op code) resolved by fitment(VIN) → part numbers (following supersessions to the current number).
2. **Probable parts** = add-on model P(op | vehicle, mileage, service type, history) × BOM(op). Shown as *soft risk*; pre-staging is suggested above a threshold.
3. **ATP timeline** per (store, part): `ATP(t) = on_hand − reserved(≤t) + inbound_P80(≤t)`.
4. **Shortage** when `ATP(need_time) < qty`, where need_time = planned start + setup offset.
5. **Risk score** = P(part not ready by need_time), combining ATP, stock confidence and the ETA distribution, × severity (cost of delay). Bands: green < 0.15 ≤ amber < 0.5 ≤ red.
6. **Reason generator** (deterministic): the evidence behind each flag, e.g. "Reserved by RO #4452 at 07:40", "Vendor P80 ETA 14:20 > need 11:15", "Bin last counted 41 days ago".
7. **Checkpoints:** `APPOINTMENT_BOOKED`, `RO_OPENED`, `RO_LINE_ADDED` and any inventory/inbound change re-check the affected ROs only (incremental, not a full rescan).

### 5.2 Sourcing (F20–F25)
1. **Candidates** for (part_no, qty, need_by): own on-hand and inbound → equivalents (supersession, aftermarket/reman if allowed by RO pay type) → sister stores (via negotiation) → network stores (visibility policy) → vendors (cut-off and delivery-run math) → OEM (stock vs. emergency).
2. **Ready time** = source prep + transport (distance × road factor / avg speed, or the vendor's delivery run) → P50/P80.
3. **Landed cost** = part cost (or transfer price) + freight/surcharge + runner cost.
4. **Cost of delay** = each candidate goes through the optimizer what-if (5.3): the objective difference vs. the best option = lost labor GP from idle hours + promise-breach penalty + loaner cost. The UI shows the breakdown.
5. **Confidence** = source reliability × stock confidence.
6. **Negotiation (F23):**
   ```
   Requester agent → TransferRequest{part, qty, need_by, offer_price}
   Supplier agent  → checks own ATP over its next 48h of appointments + safety stock
                    → ACCEPT | COUNTER{qty or ready time} | DECLINE{reason, suggestion}
                    → if supplier policy requires it: queued in the supplier's Parts Desk for human approval
   Requester agent → re-solves with the confirmed option
   ```
   Messages appear in an **"Agent conversation" panel** so judges see two agents negotiating.

### 5.3 Joint optimizer (F30–F35): CP-SAT formulation (as built)
- **Time:** minutes; starts on a 5-minute grid (today's plan uses 5-minute slots, so a coarser grid would force needless moves).
- **Jobs:** every open RO that isn't in progress or about to start (20-minute freeze), the flex backlog, and **resume jobs** for stalled cars. In-progress work, lunches and frozen jobs are fixed busy intervals.
- **Bays follow the tech:** a tech works in their home bay, any shared special-equipment bay (alignment, EV/HV, express) the job needs, or the **overflow pool** (general lifts with no home tech, modeled as one cumulative resource). This removes most of the symmetry and keeps plans realistic.
- **Decision variables:** start `s_j` (5-minute grid), tech literals `x[j,t]` with tech-specific durations (efficiency), bay literals per (job, tech), source literals `z[j,o]` per short part (top 4 options from the sourcing ranker), `sched_j`.
- **Constraints:** skills/certs, shift windows, NoOverlap per tech and named bay, cumulative on the pool, release = max(now, arrival, inbound ETA, chosen source's P80), user pins. A **stalled, pinned car holds its lift** from now until it's finished, or all day if it isn't.
- **Objective (cents):** labor GP of work done today (internal work at 50%) + net value of each source (parts margin − friction) − lateness ($2.50/min waiter, $0.50/min drop-off) − fixed promise breach ($150/$60) − churn (tech/bay switch $45, later $1.00/min, earlier $0.10/min, any time move $10) − handoff of a half-done job ($25) − unscheduled customer work ($300) − a torn-down car left overnight ($450) + a tiny earliness tie-breaker.
- **Solve:** 3-second limit on all but 2 cores; the current plan seeds the search. Benchmarked on the demo's hardest moment (10:20 stall): 3-second plans land within ~2.6% of the proven optimum. Plans are **cached per shop state**, so the same state always shows the same plan. If CP-SAT can't answer, a fallback keeps today's plan and takes each part's best-ranked source.
- **Plans** carry before/after metrics, a plain-language change list with reasons ("because the inverter coolant pump arrives 10:25 AM"), and the world version they were computed on. Applying a plan for a changed shop is rejected (stale), and applying it executes the chosen sourcing (transfer requests and orders).
- **What-if** re-plans the day with one source forced and compares it against the plan on screen. If the alternative is better, it says so.
- **Drag-to-reschedule** pins a job to a bay and time. Moves that can't work get a plain reason before solving (wrong equipment, bay busy until X, car not here yet).

### 5.4 Simulator (F80–F84)
- Priority queue of timestamped events; the clock advances event by event (or by real time × speed).
- **Scenario file** = seed + world config + scripted events; random events come from seeded distributions.
- **Policies** plug in as `on_event(world) → actions`:
  - `ReactivePolicy` (baseline): shortages are found at job start; the clerk takes 30–60 min to source (sampled); the first available option is taken; the bay waits or gets an ad-hoc fill with probability p; no reservations.
  - `PartsPilotPolicy`: detector + sourcing + optimizer + policy engine (auto-approves in Auto mode; scripted approvals in headless Monte Carlo).
- **Monte Carlo:** headless runs of N seeded days per policy (multiprocessing) → metric distributions → `impact_report.json` for the dashboard and deck.

**As built (M5).**
- **The floor obeys physics.** Time advances in 5-minute slices. A job starts only when its car is in, its technician is free and on shift, and its lift isn't holding a stalled car; otherwise it slides (and everything after it). A tech who goes home has their jobs handed to a free qualified tech, or they wait. A stalled job resumes on its own when its parts arrive and the tech is free; a plan can schedule the resume instead. Walk-ins are squeezed into the first gap. Stock the system shows but the shelf lacks (phantom units) surfaces at the pick.
- **What happened is logged, not inferred:** work segments per technician, one episode per shortage (when it was seen, at which checkpoint, how and when it was sourced, when it arrived), and counters per store. KPIs (`engine/kpi.py`) are computed only from these.
- **Live clock** per session (`sim/clock.py`): run, pause, 30×–600×, step, skip ahead, optional random disruptions; reviewing a plan pauses it. A **disruption menu** turns "vendor slips", "no-show", "walk-in", "tech out", "part not on the shelf", "inspection finding" or "OEM backorder" into a concrete ARC event against the current state.
- **Headless days** (`sim/headless.py`): `Reactive` (the baseline above, plus a foreman who hands idle techs backlog work half the time, and parts ordered only after the customer approves by phone) and `Copilot` (Auto mode at the main store; a manager who clears the inbox within ~5 minutes; re-plans after a material change, kept only if they lower a simple cost of late customers, stalls and idle time). Suppliers, customers and vendors are a seeded `People` object: the same question gets the same answer in both runs.
- **Random days** (`build_random_day`) generate ~55 repair orders with realistic promises, sister-store days and stock that is *not* topped up; `random_agenda` plans findings (from the add-on rules), walk-ins, no-shows, a sometimes-sick tech and phantom stock — identical for both policies.
- **Impact today** replays this session's shop events (plus story moments still ahead) both ways to closing time; **Monte Carlo** (`python -m app.sim.montecarlo`) runs 100 paired days into `app/data/reports/impact_report.json` (deterministic solver, reproducible).
- **Solver weights** were rebalanced so customer promises always outrank backlog: an hour late on a drop-off now costs more than a two-hour recon earns, and sending a customer home "not today" costs $800 plus the lost labor.

### 5.5 Policy engine and audit (F40–F44)
- Rules in YAML per store, e.g.
  ```yaml
  - action: TRANSFER_REQUEST
    when: {source: group, cost_lte: 150, distance_mi_lte: 20}
    mode: auto            # auto | approve | block
  - action: CUSTOMER_MSG
    mode: approve         # always human-approved
  ```
- The autonomy tier sets the default mode per action type; rules override it. Every decision returns `{mode, matched_rule, reason}`, shown on the card ("Needs approval: cost $212 > $150 auto limit").
- **Audit:** append-only. `hash = sha256(prev_hash + canonical_json(entry))`. A "verify chain" button in the UI checks it. Reversible actions (schedule commit, a transfer not yet dispatched) have an **Undo**.

**As built (M4).**
- Rules live per store as typed `PolicyRule`s (edited on the Policies page, saved as a `POLICY_UPDATED` event), not YAML. First match wins; "block" rules bind people too; a person's own click counts as approval. Assist runs only shelf counts on its own; customer texts wait for a person unless an Auto-tier rule allows them. A "Try it" panel evaluates a draft policy against a made-up action without saving.
- Every action carries the event it would run. Auto and human approvals both go through one `ACTION_DECIDED` event; `ingest` then lets the autopilot react in bounded rounds, so detection → draft → approval → execution → re-detection is one pipeline.
- Human clicks (choosing a source, applying a plan) become actions too: an open draft for the same thing is approved rather than duplicated. Drafts expire when their reason goes away. A rejected or undone source is never proposed again for that job; the next-best one is.
- Customer-pay work found mid-repair waits for the customer's reply (texts in English, Spanish or Hindi); a decline removes the line and cancels its transfers and orders. Stale shelf counts become count tasks; a short count becomes a real shortage.
- The audit page has a tamper test: it edits one entry in the sandbox and shows the chain break at that entry.

### 5.6 KPI definitions (state these the same way everywhere)
- **Idle bay-hours:** bay open AND a compatible tech available AND no job in progress, during operating hours.
- **Recovered labor gross profit:** Δ billable (flagged) hours × effective labor rate ($182, NADA 2025) × labor GP% (70%).
- **Promise-kept rate**, **% of shortages caught before the bay is committed**, **time-to-source** (detection → confirmed source), **fill rate by source**, **reschedules**, **expedite freight $**, **tech flagged hours protected**.

---

## 6. Agent layer (F50–F58)

### 6.1 Runtime
- `LLMProvider` interface (`chat_stream(messages, tools)`, `live_session(tools)`) → `GeminiProvider` (default); `ClaudeProvider` optional.
- Gemini `google-genai` SDK with function calling; **our own tool loop** inside FastAPI streams tokens to the UI over WebSocket. Text agent model: env `PP_LLM_MODEL` (default `gemini-4-hydrogen`). Voice model: env `PP_LIVE_MODEL` (default `gemini-3.8-live`). Model IDs and SDK calls are checked against Google's docs at implementation time.
- Stable system prompt and tool declarations (cache-friendly); live state comes only through tool results, never pasted into the prompt.
- Tool arguments validated with Pydantic before running; invalid calls return an error to the model rather than executing.
- **Quota protection:** per-session and global rate limits, retry with backoff on 429, short replies by design. The free tier's per-minute/per-day limits could run out during judging, so **enable billing on the Gemini key before submission** (cost at demo volume is small).
- **Model fallback chain** (measured 2026-11-29 on our key: `gemini-4-hydrogen` ~2.8 s with correct tool call but intermittent 503 "high demand"; `gemini-3.5-flash-lite` ~1.1 s with correct tool call; `gemini-3.8-flash` 50–70 s or 503, so not used for interactive turns): `gemini-4-hydrogen` → `gemini-3.5-flash-lite` → deterministic. 8 s per-attempt timeout, no retry on the same model during a live turn, a short circuit-breaker on a model that keeps returning 503s, and the model that actually answered shown in the trace.
- **Fallback:** if there's no API key, all models fail, quota is exhausted, or the chain times out → deterministic intent parser + templates (F54). The UI shows a small "offline mode" badge.

### 6.2 Tools (thin wrappers over engines; the LLM never sees raw PII)
| Tool | Purpose |
|---|---|
| `get_service_board(store_id, window)` | Bays, jobs, idle gaps |
| `list_at_risk_ros(store_id)` | Radar items with reasons |
| `explain_ro(ro_id)` | Parts, ATP, evidence |
| `find_sources(part_no, qty, need_by, ro_id)` | Ranked candidates incl. equivalents, cost of delay |
| `what_if(ro_id, forced_choice)` | Re-solve and objective delta |
| `propose_plan(store_id)` | Run the optimizer → plan_id + diff |
| `request_transfer(...)` / `create_vendor_po(...)` | **Proposes** an action → policy engine → card |
| `draft_customer_message(ro_id, intent, language)` | Template-filled draft (no contact data sent to the LLM) |
| `report_issue(ro_id, description)` | Tech stall report → op code + parts → `RO_LINE_ADDED` |
| `identify_part_from_image(image_id)` | Vision (P2) |
| `get_kpis(store_id, period)` / `get_impact()` | Dashboard numbers |
| `get_stocking_recommendations(store_id)` | Learning loop |
| `navigate(view, params)` | **Client-side tool**: the UI moves (voice navigation) |

Approval is **not** an LLM tool. The agent can bring up a confirmation; only a human click or a spoken "confirm" (checked against the logged-in role) executes it.

### 6.3 Prompting
- System prompt: role, dealership vocabulary, "numbers only from tools", "keep spoken replies under 2 sentences, show details on screen", language mirroring, refuse out-of-scope requests politely.
- Per-session conversation memory; older turns summarized past ~30 turns.
- **Trace:** every tool call (name, input, output summary, ms) is stored and streamed to the trace panel.

### 6.3a As built (M6)
- **Loop** (`agent/runtime.py`): our own tool loop over `google-genai` streaming with automatic function calling off; up to 5 steps and 4 calls per step; text streams to the browser as NDJSON over HTTP (per user, never over the shared session socket). Earlier turns are kept as plain text only, so tools re-fetch live data and a fallback model can continue the conversation.
- **Provider** (`agent/provider.py`): `gemini-4-hydrogen` (thinking LOW) → `gemini-3.5-flash-lite` (thinking MINIMAL) → offline. The API rejects deadlines under 10 s, so the 8 s first-chunk budget is enforced client-side; a model with two failures in a minute is skipped for a minute. A failure before anything is shown restarts the turn on the next model; the trace names the model that answered and why it fell back.
- **Tools** (`agent/tools.py`, 15): risk list, RO explanation, sources, what-if, plan, prepare a transfer/order, draft a text, report a finding, board, KPIs, impact, briefing, inbox, policy, navigate. Each authorizes against the signed-in persona (role and store), never against model-supplied identity; store ids are an enum. Outputs are built field by field, then scrubbed: identity fields dropped and customer names replaced by "the customer" (staff names kept). Message bodies never reach the model.
- **Nothing executes from chat.** Transfers, orders and texts come back as cards that wait for a click even in Auto mode ("Prepared in chat for …"); findings come back as a confirm card; plans open on the board for apply/discard. Navigation is an allowlist of in-app paths.
- **Offline engine** (`agent/fallback.py`): rule-based intents and templates in English, Spanish and Hindi over the same tools.
- **Briefings** (`agent/briefing.py`): morning brief and end-of-day summary composed deterministically from the shop state.

### 6.4 Agent eval (F91)
- `evals/utterances.yaml`: ~60 cases × expected tool + key args (e.g., "¿Qué trabajos están en riesgo hoy?" → `list_at_risk_ros`).
- Runner reports tool-selection accuracy and argument accuracy per language; the result goes in the README and deck ("96% tool accuracy across 3 languages").

---

## 7. Voice design (F60–F66)

| Aspect | Design |
|---|---|
| Input | Push-to-talk button (+ hold `Space`) or a hands-free "conversation mode" toggle; live transcript appears in the chat box |
| Primary path | Browser AudioWorklet captures 16 kHz PCM → `/ws/voice` → backend relays to a **Gemini Live** session (same tool declarations as the text agent) → 24 kHz PCM audio + transcripts stream back. Tool calls run in-process on the backend, with the same policy checks |
| Barge-in | Native in Gemini Live: when the user talks, playback stops and the model listens |
| Languages | Gemini Live handles en/es/hi natively; replies in the speaker's language |
| Fallback path | No key or quota exhausted → Web Speech API (`lang` = en-US / es-US / hi-IN) → text agent → speechSynthesis; offline → rule-based intent grammar for ~25 core commands; unsupported browser → `/voice/stt` (faster-whisper, P2) |
| Output | Short spoken summary + full detail on screen (cards, timeline highlights) |
| Actions | Spoken read-back + "confirm/cancel"; also clickable; role-checked; logged as `actor=user(voice)` |
| Navigation | `navigate` client tool: "show Bay 3", "open the parts desk", "switch to Northgate" |
| Tech hands-free | Tech app has a large mic button: "RO 4460, water pump leaking" → `report_issue` → reply: "Pump not in stock. Westside has one, ready 11:40. I've moved you to RO 4475 in Bay 5 meanwhile." |
| Proactive alerts (P2) | New red risk → optional spoken alert |
| Accessibility | Every voice action has a keyboard/click path; transcripts make it usable for deaf/hard-of-hearing users |

### 7.1 As built (M7)
- **Relay** (`agent/voice.py`, `api/routes_voice.py`): `WS /api/voice/ws`, authenticated with the session token in `Sec-WebSocket-Protocol` like the session socket, staff seats only, Origin checked. Binary frames are audio (16 kHz PCM in, 24 kHz PCM out); text frames are JSON events (the chat's turn events plus `voice_ready`, `turn_start`, `heard`, `interrupted`, `armed`, `decided`, `voice_closed`). The relay holds one `gemini-3.8-live` session per seat. It uses native audio with voice "Kore", transcripts both ways, automatic VAD (700 ms of silence ends a turn) and sliding-window context compression. When Google rotates the connection, the relay resumes it with its handle and the browser never notices.
- **Same tools, same rules.** The Live session declares the persona's tools (the chat's 15, filtered by role) plus `confirm_by_voice`. Tools run in-process with the signed-in persona, and their output is scrubbed exactly as in chat. Spoken turns are saved to the same conversation, so the dock's transcript and trace show them, and the chat can continue from them.
- **Spoken confirmation** (`agent/confirm.py`, `api/spoken.py`). A tool that prepares something (a transfer, order, text, plan or new work) *arms* that one item. `confirm_by_voice` only relays the person's answer. The server acts only if all of these hold:
  1. PartsPilot spoke after arming it (the read-back).
  2. The person began a new utterance after the read-back began, and the mic actually carried speech after that point (a late transcript can't stand in for it).
  3. The model relayed it in a later reply that started after that utterance. The model can't pre-confirm, and a "do X, yes confirm" in one breath is refused however the transcripts arrive.
  4. The answer was spoken, not typed. As a whole it must be a short confirm built only from confirm words, filler and the item's name, in English, Spanish or Hindi: "yes, send the transfer" counts; "is it approved yet?" and "send it to Westside instead" don't. A "no" from either side cancels.
  5. It was armed in the last three minutes.

  It then runs through the on-screen button's own code (role, store, policy, staleness, no double-adding), and the audit log names the actor "Name (by voice)". Results are scrubbed of customer names before the model or the history sees them, and a typed turn disarms whatever was waiting.

  An independent review found 10 defects in the first version, two of which defeated the gate; each now has a regression test. Measured live: question to first spoken word in about 1.0 s (target 3 s), and read-back plus confirm work in English, Spanish and Hindi.
- **Browser** (`lib/voice/`):
  - An AudioWorklet downsamples the mic to 16 kHz.
  - A gapless player handles the reply and stops instantly on barge-in.
  - Hold the mic or Space to talk; a tap switches to hands-free (talk over the reply to interrupt).
  - Audio captured while the socket opens is buffered, so the first words aren't lost.
  - The voice bar shows state, the live caption and a "Say confirm or cancel" chip. The orb uses the AI gradient (agent-only).
- **Fallback.** If Live is unavailable (no key, quota or outage, with a 60 s breaker), the browser's own speech recognition (EN/ES/HI picker) sends the words to the chat agent marked `via: voice`, and speech synthesis reads the first two sentences. A spoken confirm on this path is checked by the same gate without any model.
- **Limits:** six concurrent Live sessions in total, one per seat (a new tab replaces the old). Inbound audio is capped at 1.25× real time. A session closes after 90 s of quiet or 15 min, and spoken turns share chat's per-session rate limit.
- **Verification:** 50 backend tests cover the grammar in three languages, the gate rules, permissions in both directions (a technician's or another store's "confirm" can't approve a Downtown transfer; the advisor's can), the relay against a scripted Live session (read-back → confirm, late transcripts, typed answers, failing tools and sends, resumption, the failure breaker, name scrubbing) and the socket's auth. `frontend/scripts/voice-e2e.mjs` drives the real app in Chromium with a WAV file as the microphone, through Gemini Live, read-back and spoken confirm.
- **Not built:** server-side Whisper/Piper fallback (F65; Firefox users type), and spoken proactive alerts (F64).

---

## 8. Screens

1. **Persona picker / demo login:** Service Manager (Downtown), Parts Manager (Northgate), Advisor, Technician (Ravi, EV-cert), Customer link.
2. **Control Tower:** KPI strip (idle hours today, $ recovered, at-risk count, promise-kept %); bay timeline; Radar; Action inbox; Agent feed; Sim controls (play/speed/jump, inject disruption menu); Ask PartsPilot dock (chat + mic + trace toggle).
3. **RO drawer:** lines and parts with ATP status; evidence list; sourcing comparison (cards + mini timeline per option + cost-of-delay breakdown); what-if buttons.
4. **Plan diff:** before/after timeline overlay, moved jobs highlighted, change list, objective breakdown, Approve / Modify / Reject.
5. **Parts Desk:** network request inbox (accept/counter/decline with the agent's recommendation), outgoing orders and transfers, verify-picks, tomorrow's pre-pull list, stocking suggestions.
6. **Network map:** stores, where the selected part is, live transfer routes and ETAs.
7. **Technician app (mobile):** my queue, current job, report issue (voice/photo), scan to confirm pick, next job with bay and staged bin.
8. **Customer page:** status timeline, plain explanation, choice of wait / loaner / reschedule.
9. **Impact & Analytics:** with vs. without (today), Monte Carlo distributions, shortage heatmap, fill rate by source, time-to-source, learning-loop suggestions.
10. **Policies & Autonomy:** tier toggle per action type, rule editor, guardrail preview.
11. **Audit log:** filterable, entry detail with rationale and data snapshot, verify chain, undo.

Design language and quality bar: see §8A.

### 8.1 As built (M8: personas, network, learning)
- **Technician app** (`/tech`, `api/routes_tech.py`). A phone-first page for the new Maria Gonzalez seat (RO 4460, Bay 1):
  - It shows today's jobs with the one thing to do next, sent as structured data and phrased in the technician's language.
  - Parts are listed per line: in hand, bin, on order with ETA, or waiting for the customer.
  - Start and finish go through the same shop events ARC sends.
  - **Scan to confirm a pick**, by camera (`BarcodeDetector`) or typed. Supersessions and approved equivalents count, numbers match with or without dashes, and a wrong part is flagged and audited before it goes in.
  - "Bin empty?" raises `PICK_SHORT`, so the shortage flow starts on its own.
  - Problem reports go hands-free through the M7 voice path, with a big hold-to-talk button and a spoken confirm.
  - Only the technician's own jobs can be touched; other technicians and staff are refused in both directions.
- **Customer status page** (`/status`, `api/routes_status.py`). It is built for the customer field by field, with nothing internal: no technicians, costs or risk. It shows:
  - an honest ready time and progress;
  - what's holding the car up, in plain words in the customer's language;
  - the work, with "needs your OK" where it applies;
  - one-tap answers to the texts.

  Replies now change the plan. A **loaner** makes the job a drop-off. **Reschedule** moves pickup to tomorrow morning, or moves the visit itself if the car hasn't arrived; a customer's own choice isn't counted as a broken promise. In both cases PartsPilot re-plans and puts the result through store policy (Assist: a card for the manager).
- **Translations** (`lib/i18n.ts`): English, Spanish and Hindi for the technician app and the customer page, switchable on both.
- **Network map** (`/app/network`, `GET /api/network/map`). A hand-drawn SVG (no map tiles) showing:
  - the group and opt-in partners at their real bearings, with square-root distances so close stores don't overlap;
  - driving miles and stock for the selected part (on hand and spare, or "private");
  - live transfer arcs, with progress for those on the way;
  - vendor deliveries in flight, and the parts the group is short of right now.

  Network endpoints are staff only. Previewing "as another store" can never reveal a private shelf.
- **Learning loop** (`app/learning/`):
  - **History.** `history.py` plays 60 seeded days at Downtown the way the store worked before PartsPilot (`history.json`: 816 stalls, 2,387 chances for extra work).
  - **Learned rates.** `train.py` learns how often each "while you're in there" finding really happens: a Beta-binomial per rule, with the rule of thumb as a prior worth 8 jobs. On the last 12 days, which the fit never sees, it beats the rules of thumb by 19% in Brier score (0.127 → 0.102). The rules of thumb overstate findings about 2×; rotors after front pads are 55% by the rule and 25% observed.
  - **Where the rates show.** RO panels show the learned rates. The simulator's "physics" still uses the rules, so learning doesn't change the world it learns from.
  - **Insights page** (`/app/insights`): parts that keep running short, with a suggested minimum stock and its value; aging stock to move to a store that needs it or return before the OEM window closes; a shortage heatmap; how shortages got solved before (vs with PartsPilot); and the learned rates with 95% intervals.
  - **How values are stated.** Each stall is valued at the labor gross profit on the line it stopped, never more than the $91 an average stall cost in the Monte Carlo. Values are labeled "up to".
### 8.2 As built (M9: platform)
- **MCP server** (`app/mcp_server.py`, mounted at `/mcp/`; Streamable HTTP, stateless, JSON responses):
  - **Tools.** The agent's 14 tools; `navigate` is left out because it only moves the screen. Argument schemas are generated from the same Pydantic models, and every call runs through the chat's `call()`: authorized as the seat behind the token, with output scrubbed of customer identity.
  - **Auth.** The bearer token is a PartsPilot session token, checked by the SDK's own token-verifier middleware. Missing, invalid, expired or customer tokens get a 401.
  - **Prepared items.** They come back as plain summaries with what has to happen next ("A person approves or rejects it in PartsPilot's inbox"). Nothing executes over MCP.
  - **DNS-rebinding protection.** Only our hosts are allowed.
  - **In the app.** The seat menu has "Connect another agent (MCP)": the endpoint, this session's token (masked by default) and ready-to-paste Claude Code / JSON config.
  - Exit check: an external client can list at-risk ROs and propose a plan.
- **Trip consolidation** (F24). Transfers on the same route and run (the same shuttle, or hot shots within 30 minutes of each other) count as one trip. The Network page shows trips, miles, and miles and CO₂ saved (0.404 kg/mile, EPA average).
- **Landing page** (`/`):
  - the story in one scroll;
  - a before/after mini bay board;
  - measured results from a public, aggregate-only endpoint (`GET /api/public/summary`: no session data, cacheable);
  - how it works, the five seats, the agent's guardrails, the architecture, and "Launch the live demo".
  - Lighthouse (production build, mobile throttling): performance 91–92, accessibility 100, best practices 100, SEO 100. Every screen lazy-loads, vendor UI code is no longer one shared chunk, and a small boot splash paints before the JavaScript.

- **Not built in M8:**
  - vision part ID (F56);
  - Twilio SMS (F77);
  - translation of the office screens (F79's P2 half);
  - learned vendor ETAs, which stay as the configured P50/P80.

---

## 8A. Frontend design system and quality bar

**Goal:** it should look like a product Tekion shipped, not a generated dashboard. The quality bar is Linear, Vercel and Stripe dashboards for craft, and tekion.com for brand.

### 8A.1 What "AI-generated UI" looks like, and what we do instead
| Generic tell | PartsPilot rule |
|---|---|
| Purple-blue gradients everywhere, glassmorphism | Warm neutral base + **one** brand accent. Gradient is reserved for the AI's presence only (see 8A.2) |
| Big rounded cards with drop shadows, airy and empty | Dense, information-first layouts; 1px hairline borders; small radii (6 px controls, 10 px panels) |
| Stat cards with green up-arrows and fake numbers | Every number is live, traceable, and clickable to its source (the trace or audit entry) |
| Spinners and "AI is thinking…" | The agent shows its *actual steps* (tool trace), and skeletons match the final layout |
| Emoji, stock icons for everything | A custom domain icon set (lift, EV bay, alignment rack, part box, runner van) + Phosphor icons for UI chrome |
| Inter in every weight, proportional numbers | Geist + **Geist Mono** for RO/part numbers, times and money; `tabular-nums` everywhere numbers align |
| Animations for decoration | Motion only where it explains a change: plan-diff morph, now-line, KPI tickers. Respects `prefers-reduced-motion` |
| Copy like "Welcome back! 👋" | Real dealership language: RO, flagged hours, waiter, promise time, ATP, pre-pull |
| Only the happy path designed | Every component has loading, empty, error, offline and permission-denied states |

### 8A.2 Brand tokens (taken from Tekion's public design system on tekion.com, adapted)
| Token | Value | Use |
|---|---|---|
| `--brand` | `#00C3B4` (Tekion primary teal) | Primary actions, focus ring, selected state, PartsPilot mark |
| Dark surfaces | `#0A0C10` / `#14181F` / `#1D232F` (Tekion's AI background set) | Dark theme: page / panel / raised |
| Dark text | `#FFFBF7` / `#E0DBD7` / `#AFAFAF` (warm, not pure white) | Primary / secondary / tertiary |
| Light surfaces | `#FFFFFF` / `#FBF9F9` / `#F6EDED` (warm neutrals) | Light theme: page / panel / subtle |
| Borders | `#EBEBEB` light · `#363636` dark | Hairlines |
| Status | success `#16A34A` · warning amber · error `#DC2626` · info `#2563EB` | Status only, always paired with an icon |
| **AI gradient** | `#087AFF → #01B3FF` and `#967ADC → #EC87C1` (Tekion's own gradient tokens) | **Only** for the agent: voice orb, agent avatar, "proposed by PartsPilot" marker. The color itself tells you "the AI is acting here" |
| Signature detail | Corner-plus / L-shape border accents (a tekion.com motif) | Hero panels and the landing page only; used sparingly |

Both light and dark themes are designed separately (dark isn't just light inverted). Dark is the default for the Control Tower, light for the Customer page.

### 8A.3 Component sources
- **shadcn/ui** (via the shadcn CLI and registry) as the primitive layer: Radix accessibility, restyled entirely with our tokens, so it doesn't look like stock shadcn.
- cmdk (command palette), sonner (toasts), vaul (mobile drawers in the Tech app), react-resizable-panels (Control Tower layout), TanStack Table + Virtual (dense tables), Motion (layout animations), react-map-gl/MapLibre.
- **Custom-built:** bay timeline, voice orb (audio-reactive canvas), sourcing comparison, plan diff, agent trace, agent-conversation panel. These are the signature pieces and shouldn't come from a template.
- Landing page only: a few carefully chosen animated pieces (e.g., an animated beam showing agent-to-agent negotiation), never on working screens.
- Charts follow the dataviz guidelines (validated palette, accessible contrast, consistent light/dark).

### 8A.4 Layout and interaction
- 4 px spacing grid; type scale 12 / 13 / 14 / 16 / 20 / 24 / 32; 32 px dense rows, 40 px comfortable.
- Control Tower: resizable panels (Radar · Timeline · Inbox) + a dockable Ask PartsPilot panel; persistent voice orb.
- Keyboard-first: ⌘K, `J/K` to move through Radar items, `A` approve, `E` explain, `?` shortcut sheet.
- Timeline: hover card per job (RO, tech, parts status), context menu, drag-to-reschedule (F97), zoom (15 min → full day).
- Optimistic UI with server reconciliation over WebSocket; live updates animate in, without layout jumps.

### 8A.5 Quality process
1. **Tokens and primitives first**: a `/lab` route shows every component in every state, both themes. That's where design review happens.
2. **Visual QA loop** with Playwright screenshot scripts: after each screen, screenshot it at 1440 / 1024 / 390 px in light and dark, review against this section, refine. Repeat until it meets the bar.
3. **Visual regression**: Playwright `toHaveScreenshot` on key screens.
4. **Accessibility**: axe-core checks in Playwright (zero serious violations), full keyboard pass, screen reader labels.
5. **Performance**: Lighthouse ≥ 90 on the Control Tower and landing page; route-level code splitting.

---

## 9. API surface (summary)

```
POST /auth/demo-login {persona}               → JWT (role, store)
POST /sessions                                → new sandbox World (seed, scenario)
GET  /stores/{id}/board?from&to               → bays, jobs, idle gaps
GET  /stores/{id}/risks                       → radar items
GET  /ros/{id}                                → RO detail + evidence
GET  /ros/{id}/sources                        → ranked options + cost-of-delay
POST /ros/{id}/what-if {forced}               → objective delta
POST /stores/{id}/plan                        → optimize → plan + diff
POST /actions/{id}/approve|reject|modify|undo
GET  /network/parts/{part_no}                 → visibility-filtered availability
POST /transfers/{id}/respond {accept|counter|decline}
POST /events                                  → ARC-shaped ingestion (simulator uses it too)
POST /sim/{control}  {play|pause|speed|jump|inject}
GET  /impact/today · /impact/montecarlo · /analytics/*
GET  /audit?filters · /audit/verify
POST /agent/chat (streams via WS)  · POST /voice/stt (P2)
WS   /ws?session=…  → world.*, plan.*, action.*, agent.token, agent.trace, notify.*
WS   /ws/voice?session=…  → PCM in / PCM + transcripts + tool events out (Gemini Live relay)
```

---

## 10. Non-functional targets

| Area | Target |
|---|---|
| Re-plan latency | ≤ 3 s for a 12-bay / 8-tech / 45-job day (optimal or within ~3% of optimal) |
| Agent | first token ≤ 1.5 s; voice round-trip (speech end → speech start) ≤ 3 s |
| UI | 60 fps timeline animation; usable on a laptop and a phone (Tech app) |
| Reliability | demo path works with LLM off, mic off, network map tiles off |
| Security | demo JWT + RBAC; rate limits on `/agent` and `/voice`; CORS locked to the frontend origin; Gemini key only on the server (voice is relayed, never browser-direct); secrets only in env vars, `.env` git-ignored; synthetic data only; PII never sent to the LLM. We'll do a security pass before deploying |
| Isolation | one World per session; idle sessions removed after 30 min; max sessions capped |
| Observability | structured logs; agent trace; solver stats (time, gap, fallback used) shown in a debug panel |

---

## 11. Repository layout

```
TekQubit-PartsPilot/
├─ README.md
├─ docs/  IMPLEMENTATION_PLAN.md · architecture.md · demo-script.md · judge-faq.md · ideation/
├─ backend/
│  ├─ pyproject.toml
│  ├─ app/
│  │  ├─ main.py · config.py · security.py
│  │  ├─ api/            routes_*.py, ws.py
│  │  ├─ domain/         models.py, events.py
│  │  ├─ data/           adapter.py, mock_arc.py, generator/, scenarios/
│  │  ├─ engine/         detector.py, atp.py, fitment.py, sourcing.py, negotiation.py,
│  │  │                  logistics.py, optimizer/{cpsat.py, greedy.py, whatif.py},
│  │  │                  policy.py, executor.py, audit.py
│  │  ├─ ml/             addon_model.py, eta_model.py, train.py, artifacts/
│  │  ├─ sim/            clock.py, world.py, injector.py, policies/{reactive.py, partspilot.py}, montecarlo.py
│  │  ├─ agent/          loop.py, tools.py, prompts/, fallback.py, pii.py, trace.py
│  │  ├─ comms/          templates/{en,es,hi}/, sms.py
│  │  ├─ analytics/      kpis.py, learning.py
│  │  └─ mcp_server.py   (P2)
│  ├─ evals/             utterances.yaml, run_eval.py
│  └─ tests/             unit/, property/, scenarios/
├─ frontend/
│  ├─ src/ app/ (routes) · features/{control-tower, parts-desk, tech, customer, network, impact, policies, audit}
│  │       components/{timeline, radar, action-card, sourcing, chat, voice, trace, map, charts}
│  │       lib/{api, ws, voice, i18n, store} · styles/
│  └─ e2e/               demo.spec.ts (Playwright)
├─ scripts/              generate_world.py, train_models.py, run_montecarlo.py
├─ infra/                docker-compose.yml, backend.Dockerfile, frontend.Dockerfile, render.yaml
└─ .github/workflows/ci.yml
```

---

## 12. Build plan

**Build order, not a timeline.** Every milestone is built end to end (backend + frontend together) and ends with something that works and can be shown. A milestone is done only when its exit criteria pass, tests are green, and its screens pass the §8A visual QA loop.

| M | Backend | Frontend | Exit criteria |
|---|---|---|---|
| **M0 Foundations** | Repo, CI, FastAPI skeleton, domain models, event envelope, session/World, adapter interface, `LLMProvider` interface | Vite app, **design tokens + `/lab` gallery**, theme (light/dark), layout shell, routing, persona login, WS client, TS types generated from Pydantic | Both apps run with one command; `/lab` shows the base primitives in both themes |
| **M1 World + Detect** | World generator + demo scenario; fitment/BOM; ATP ledger + reservations; detector + reasons; stall handler | Bay timeline (read-only, idle gaps), Radar, RO drawer (parts + evidence) | Booking the brake job turns amber with the correct reason; adding a line mid-RO shows `WAITING_ON_PARTS` |
| **M2 Source** | Candidate search, equivalents + policy, vendor cut-off/run math, logistics ETA, negotiation protocol | Sourcing comparison, Parts Desk inbox (accept/counter), agent-conversation panel | Northgate negotiation works end to end, including a counter-offer case |
| **M3 Optimize** | CP-SAT joint model, churn penalty, pinned vehicles, flex backlog, greedy fallback, what-if; property tests | Plan diff + animation, action cards, objective breakdown, drag-to-reschedule (F97) | Plan fills the Bay 3 gap; what-if shows the vendor option costs more; solver ≤ 2 s |
| **M4 Act + Govern** | Policy engine + tiers, executor, audit hash chain + undo, comms templates (en/es/hi), notifications | Approve/modify flows, Policies page, Audit viewer, SMS simulator, ⌘K palette (F98) | Approve → transfer + SMS + audit entry; Auto mode executes within limits; chain verifies |
| **M5 Simulate + Impact** | Event clock, injector, Reactive baseline, KPI engine, Monte Carlo runner | Sim controls, disruption menu, Impact dashboard (today + distributions) | Same day, reactive vs. PartsPilot shows a computed difference; 100-day Monte Carlo report generated |
| **M6 Agent** | Gemini provider + tool loop, tools, PII filter, trace, fallback, briefings, multilingual; eval suite | Ask PartsPilot dock + streaming, trace panel, briefings UI | Demo questions answered correctly via tools; eval ≥ 90% tool accuracy; offline mode works |
| **M7 Voice** | Gemini Live relay (`/ws/voice`), tool calls during voice, confirmation protocol, Web Speech fallback wiring, faster-whisper fallback (F65) | AudioWorklet capture/playback, voice orb, push-to-talk + conversation mode, barge-in, read-backs, voice navigation, spoken alerts (F64) | Full demo script runs by voice in English; Spanish and Hindi work; fallback chain verified |
| **M8 Personas + Learning** | ML models (add-on, ETA), stocking + rebalance, analytics endpoints, backorder playbook, vision part ID (F56), Twilio (F77, flagged) | Tech PWA (queue, voice/photo report, barcode pick), Customer page (two-way), Network map, analytics charts, full i18n (F79) | Tech reports the water pump by voice on a phone → manager sees the re-plan; customer picks a loaner → schedule updates |
| **M9 Platform** | MCP server (F58), trip consolidation (F24), OpenAPI polish | Landing page (F96) | An external MCP client can query risks and propose a plan; landing page passes Lighthouse ≥ 90 |
| **M10 Harden + Deploy** | Scenario regression, eval run, perf tuning, rate limits, session isolation, security pass, deploy | Accessibility pass, responsive pass, visual regression, Playwright demo spec, deploy | Public link works for 5 parallel sessions; Playwright demo passes; CI green; axe clean |
| **M11 Story** | Final Monte Carlo numbers, architecture doc, judge FAQ | Demo video, deck v2 with real screenshots and results, README polish | All deliverables ready |

### 12.1 Dependency chain
World generator → ATP/detector → sourcing → CP-SAT → policy/executor → simulator → agent → voice. Frontend types are generated from the Pydantic models, so both sides always share one schema.

---

## 13. Demo script v2 (~3:30, also the Playwright spec)

| t | Beat | Shows |
|---|---|---|
| 0:00 | "8:00 AM at Summit Downtown." Morning brief by voice: *"PartsPilot, what's at risk today?"* → spoken answer + Radar highlights | F55, F60, F12 |
| 0:25 | The 11:00 brake job is amber since *booking*: pads used by RO #4452 | F11, F12 |
| 0:45 | Sourcing: Northgate's agent counter-offers (keeps 1 for its own 9 AM job, gives 1), beating the vendor. "Vendor is $12 cheaper but costs 2.5 idle bay-hours" | F22, F23 |
| 1:10 | Plan diff: oil service + used-car recon job pulled into the idle Bay 3 gap; 3 changes. *"Approve the plan."* → read-back → *"Confirm."* | F30–F33, F62 |
| 1:30 | Transfer dispatched, customer SMS drafted in Spanish (customer's preference), audit entry appears | F41, F57, F43 |
| 1:50 | Clock to 10:20, **chaos:** tech on the phone app: *"RO 4460, water pump leaking"* + vendor ETA slips 90 min | F63, F13, F81 |
| 2:20 | Re-plan with minimal churn; car stays on its lift, tech moved to another job; customer picks a loaner on their phone | F31, F32, F75 |
| 2:45 | *"What if we wait for the vendor instead?"* → what-if shows the dollar difference | F35 |
| 3:00 | End of day: with vs. without (today) + 100-day Monte Carlo: "X ± Y idle bay-hours/day recovered ≈ $Z/yr per store" | F83, F84 |
| 3:20 | Close: Advise → Auto with guardrails; network effect only Tekion can build | F42, F04 |

---

## 14. Deliverables checklist (confirm against the round's rules)
- [ ] Public demo link + demo persona logins
- [ ] GitHub repo (README: problem, features, architecture, run locally, results, eval accuracy, assumptions)
- [ ] Demo video (3–5 min)
- [ ] Deck v2: real screenshots, architecture, Monte Carlo results, agent eval, roadmap, business model
- [ ] `docs/architecture.md`, `docs/judge-faq.md`, OpenAPI link

---

## 15. Risks and mitigations
| Risk | Mitigation |
|---|---|
| LLM latency, outage, or quota exhausted | Fast agent model; streaming; rate limits; billing enabled on the Gemini key before submission; deterministic fallback mode |
| Voice path fails (Live API, mic permissions, browser) | Fallback chain: Gemini Live → Web Speech → typed chat; whisper fallback (P2); demo in Chrome/Edge |
| Solver timeout or weak host | 3 s limit + best-so-far + greedy fallback; problem size kept bounded. Plan quality scales with cores: deploy the backend on ≥ 4 vCPU. Tests and CI set `PP_SOLVER_DETERMINISTIC=1` (one worker, fixed work budget) so every machine produces the same plan |
| Free-tier cold starts / sleeping backend | One always-on instance (paid tier or keep-alive) during judging |
| Judges collide on the shared link | Per-session worlds (F05) |
| Synthetic-data skepticism | Documented generator rules, seeds, sensitivity table (impact at $120 / $182 / $220 rates) |
| Scope creep | P0 → P1 gates per milestone; cut order in §12 |
| Demo flakiness | Scripted mode, deterministic seeds, Playwright rehearsal, recorded backup video |

---

## 16. Judge FAQ (prepare answers)
1. *How do you predict shortages without real data?* → Deterministic parts lists + fitment + ATP; ML only for add-on likelihood and ETA reliability; synthetic training stated openly; it plugs into ARC history.
2. *Why would dealers share inventory?* → Opt-in visibility, share only stock beyond their own needs, supplier agent protects its own schedule, transfer price rewards the seller.
3. *What does the LLM actually do?* → Orchestrates tools, explains, converses (voice, 3 languages), drafts messages. It never computes numbers or executes without policy approval.
4. *What if inventory is wrong?* → Stock confidence, verify-pick tasks, phantom-stock events handled live.
5. *How does it integrate with Tekion ARC?* → Adapter + ARC-shaped event ingestion; OpenAPI; MCP (P2) for T1.
6. *How fast is it?* → Re-plan ≤ 2 s; incremental detection on each event.
7. *How is it governed?* → Autonomy tiers, rule engine, tamper-evident audit, undo, human confirmation for anything customer-facing.
8. *How do you know it helps?* → Counterfactual simulation on identical seeded days + Monte Carlo confidence intervals.
9. *Business model for Tekion?* → Premium fixed-ops module + fee on network transfers + data moat.
10. *What about the "Dispatch Orchestrator" use case?* → Our re-planner already handles no-shows, walk-ins and absences; parts are the trigger we go deepest on.

---

## 17. Decisions
| Topic | Decision |
|---|---|
| Scope | Complete, finished product; every feature in §1 ships; no deadline-driven cuts |
| LLM and voice | Gemini (text agent + Live voice); key in `backend/.env` as `GEMINI_API_KEY` (never committed); billing enabled before judging |
| Team | Both members work end to end (backend + frontend); milestones are built full-stack |
| Repo | Private GitHub repo under `glitchygenius1502`; commits use the GitHub noreply address |
| Frontend | §8A design system; shadcn CLI for components, Playwright screenshots for visual QA (no MCP setup needed); Tekion brand tokens as reference |
| Hosting | Vercel (frontend) + Render or Fly (backend, one always-on instance); confirmed during M10 |
| Still open | Prototype round's exact submission format (video length, repo access for judges) once the organizers publish it |
