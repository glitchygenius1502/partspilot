# PartsPilot

**The Service Parts Shortage Resolver for Tekion ARC.** It catches the missing part before the car is on the lift, finds it across the dealer group, and re-plans the shop so no bay sits idle. People approve; it does the legwork.

Team Twix (Lekhni Bakliwal and Mehak Verma, IIIT Kota) · Tek-Qubit: Women of Impact 2026 · Theme 1, use case 4. Use cases 1 (dispatch) and 3 (voice lot walk) are built on the same engine.

<p align="center"><img src="docs/media/control-tower.png" alt="The Control Tower: the shortage radar on the left lists RO 4485, front brake pad set short, caught at booking; the bay board shows the day; the inbox on the right has a drafted transfer from Northgate waiting for one-click approval" width="900"></p>

**▶ [Try the live demo](https://partspilot-0dza.onrender.com/)**: pick a seat and you get your own private, simulated dealership day. It runs on Render's free plan, so after a quiet spell the first visit takes about a minute to wake up.

**▶ [Watch the 3-minute narrated story](docs/media/partspilot-story.mp4)**: the whole day, across all seven seats, played by the real app. Or press *Watch the story* in the app itself.

## What it's worth

Measured, not assumed. Each of 100 synthetic service days was played twice, the way dealers work today and with PartsPilot, with the same appointments, stock, surprises and people ([method](docs/PARTSPILOT_EXPLAINED.md#the-numbers-are-measured-not-guessed)).

| One store, average day | Today's way | With PartsPilot |
|---|---|---|
| Promises kept | 81.4% | **95.1%** |
| Jobs stalled waiting for a part | 4.5 | **0.4** |
| Time from shortage to sourced | 47 min | **under 1 min** |
| Shortages caught before the bay | 2% | **87%** |
| Idle technician hours | 26.1 h | **22.2 h** |
| Jobs finished | 53.3 | **55.4** |
| Labour gross profit | ₹34,857 | **₹37,522** |

That is **+₹2,665 a day per store** (95% CI ₹2,336 to ₹2,994), or about **₹8 lakh a year**. PartsPilot came out ahead on 94 of 100 days and level on the other 6; it was never behind. Fast shipping costs about the same as today (about ₹230 a day either way). The trade-off we report: PartsPilot re-times about 4 customer jobs a day, and each one comes with a text a person sends.

Priced for the Indian market: labour at ₹1,200 an hour with a 60% gross margin, parts at Indian MRPs with about a 20% dealer margin, and an ordinary day where about 1 job in 12 hits a missing part.

## Run it on your laptop in 60 seconds

You need Node 20.19+ and [uv](https://docs.astral.sh/uv/); uv installs Python 3.12 itself.

```bash
make setup                               # first time only
cp backend/.env.example backend/.env     # optional: add GEMINI_API_KEY for the LLM and voice
make dev                                 # http://127.0.0.1:5173
```

- **Without a key:** everything works, and the offline engine answers the agent.
- **First visit:** pick a seat on the start page (each seat offers a one-minute tour), or watch the story.
- **Your own day:** every visit gets its own private, simulated dealership day. All data is synthetic.

## Seven seats, one shop

| Seat | Where | What they do with PartsPilot |
|---|---|---|
| **Service manager** (Alex) | Control Tower | Sees every job at risk before it stalls. Approves transfers, orders and texts in one click. Re-plans the day. Books walk-ins. Watches the agents. |
| **Parts manager** (Nora, Northgate) | Parts Desk | Answers transfer requests from sister stores (her store's agent protects its own day first), plus shelf counts and network stock. |
| **Advisor** (Sam) | Control Tower | The same tools as the manager, focused on the customer. |
| **Technician** (Maria, Ravi) | Phone `/tech` | Next job, where its parts are, scan to confirm. Reports a finding hands-free: "RO 4460, the water pump is leaking". |
| **Lot & recon** (Jordan) | Phone `/lot` | Walks the lot: "U2404 needs wipers and a cabin filter" becomes a recon job the dispatcher slots into an idle bay. Finds any car. |
| **Customer** (Elena) | Phone `/status` | Sees where the car is, gets an honest ready-by time, and approves extra work from the text link. |

<table><tr>
<td><img src="docs/media/phone-tech.png" alt="Technician app: RO 4460 with each part's bin" width="260"></td>
<td><img src="docs/media/phone-lot.png" alt="Lot app: hold to talk, find a car, cars not seen in a week" width="260"></td>
<td><img src="docs/media/phone-status.png" alt="Customer status page: on time for 4:00 PM" width="260"></td>
</tr></table>

## What it does

1. **Detects.** Every job is checked against the shelf at booking, write-up, pick and on every supplier ETA. That includes phantom stock (bins whose counts drift) and the add-on work a car of this age and mileage usually needs, learned from history.
2. **Sources.** The shelf, sister stores (store-to-store negotiation between agents), the partner network, vendors and the OEM, ranked by net value with honest P80 ready times.
3. **Re-plans.** A CP-SAT optimizer schedules bays, technicians and parts sources together. The **Dispatcher agent** re-plans on its own after a walk-in, no-show, tech out, late part or finding:
   - moves no customer would notice run automatically, within the store's guardrails;
   - anything a customer would notice becomes a card for a person.
4. **Acts, under policy.** Each store chooses Advise, Assist or Auto, plus rules ("transfers up to ₹5,000 within 30 km", "never…"). Every action says which rule decided it. Customer texts always wait for a person, and every action lands in a tamper-evident audit log, with undo where it can be undone.

<table><tr>
<td><img src="docs/media/walk-in.png" alt="Walk-in sheet: the concern read as front brake pads, pads by transfer from Northgate, a slot with a ready-by time" width="430"></td>
<td><img src="docs/media/agents.png" alt="Agents panel: what each agent may do under the store's policy, with recent actions and undo" width="430"></td>
</tr></table>

## The agent

- **Ask it anything** in English, Spanish or Hindi, typed or spoken.
- **Voice:**
  - Gemini Live, push-to-talk or hands-free, with barge-in.
  - Changes need a **spoken confirm**: the agent reads the change back, you say "confirm", and the server checks the order of events and that the audio was really spoken.
- **Tools:** 20, from "what's at risk" to "quote this walk-in" and "log this car".
- **It never acts alone:** a tool that changes the shop only puts a card on screen.
- **Privacy:** customer names, phones and emails are scrubbed before anything reaches the model.
- **Offline engine:** with no key, or when the model is down, PartsPilot answers the same intents itself.
- **Eval:** 69 utterances in three languages; the right tool and arguments 100% of the time with the live models and offline.
- **For other agents:** the same tools over MCP (Streamable HTTP, session-token auth): **Connect another agent** (in the seat menu) gives a ready-to-paste config.

## Built to be trusted

- **Tests:**
  - 231 backend tests;
  - 14 frontend unit tests;
  - 23 browser tests: every seat's main flow, the full story, axe accessibility on 13 screens in both themes, and three screen sizes.
- **Accessibility:** WCAG 2.1 AA, with zero serious or critical axe issues.
- **Security:**
  - on a laptop, everything binds to loopback; the live demo is reachable only through Render's HTTPS proxy;
  - signed session tokens with per-seat authorization, and isolated sandboxes;
  - an enforcing CSP, security headers and rate limits;
  - pip-audit and npm audit clean.

  See [docs/HARDENING.md](docs/HARDENING.md).
- **Honest about what's simulated:**
  - Tekion ARC is simulated by an adapter that raises the same events a real integration would.
  - The dealership, its stock and its people are synthetic.
  - The impact numbers come from simulation, and say so on screen.

## How it's built

<p align="center"><img src="docs/submission/PartsPilot-Architecture.png" alt="PartsPilot architecture: people and agents at the top, the React web app, the FastAPI backend (REST, WebSocket, voice relay, MCP), a private event-sourced sandbox per visitor with engines, AI agents and governance, and outside services (Tekion ARC, Google Gemini, measurement, hosting)." width="100%"></p>

FastAPI and Python 3.12 run an event-sourced world per session: every change is an ARC-shaped event. The engines handle detection, sourcing, negotiation, the CP-SAT optimizer, the dispatcher, intake, the lot walk, governance and learning. A React 19 app gets live deltas over a WebSocket. Gemini handles chat and voice. See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

| Path | What |
|---|---|
| `backend/app/engine/` | Detector, sourcing, negotiation, optimizer, dispatch logic, intake, lot, policy and audit |
| `backend/app/sim/` | The world, event handlers, clock, disruptions, the headless day and the Monte Carlo |
| `backend/app/agent/` | Tools, the offline engine, Gemini (text and Live voice), the spoken-confirm gate, the Dispatcher agent |
| `backend/app/api/` | HTTP and WebSocket routes, per seat |
| `frontend/src/features/` | Control Tower, Parts Desk, Lot, Network, Impact, Insights, Policies, Audit, the phone apps, tour and story mode |
| `docs/` | [One-pager](docs/submission/PartsPilot-One-Pager.pdf), [architecture diagram](docs/submission/PartsPilot-Architecture.pdf), [Explained simply](docs/PARTSPILOT_EXPLAINED.md), [architecture](docs/ARCHITECTURE.md), [judges' FAQ](docs/JUDGE_FAQ.md), [demo script](docs/DEMO_SCRIPT.md), [deck](docs/DECK.md), [hardening](docs/HARDENING.md), [plans](docs/FINISHED_PRODUCT_PLAN.md) |

Commands:

| Command | What it does |
|---|---|
| `make check` | Lint, types and tests |
| `make e2e` | The browser suite |
| `make load` | The 5-session load test |
| `make story-voice` / `make story-video` | Re-record the narration and the video |
| `docker compose up --build` | The packaged app on `127.0.0.1:8000` (loopback only) |
| `render.yaml` | The live demo on Render: one service from the Dockerfile, deployed with **Manual Deploy** (a deploy restarts every open demo day) |
