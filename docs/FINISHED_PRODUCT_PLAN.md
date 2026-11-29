# PartsPilot: Finished Product Plan (v3)

This extends [IMPLEMENTATION_PLAN.md](IMPLEMENTATION_PLAN.md) (M1–M9, built). It turns the prototype into a finished product: two neighbouring use cases join the core, first-time users get a guided path, and M10 hardening locks it down. Deployment comes later.

## 0. Decisions (agreed 2026-11-30)

| Topic | Decision |
|---|---|
| Hero | **Use case 4, the Service Parts Shortage Resolver.** Every screen, the story and the numbers lead with it. |
| Use case 1 (Appointment & Dispatch Orchestrator) | Finished as an extension of the same engine: an autonomous dispatcher agent, walk-in intake and parts-aware slots. Not a separate product. |
| Use case 3 (Voice-first Lot Walk) | Joins through reconditioning: a lot finding becomes a recon job, which PartsPilot parts-checks and slots into idle bays. New seat: **Lot & recon associate**. |
| Dispatcher autonomy (demo default) | **Auto** for internal moves within guardrails; **Assist** (a card) for anything a customer would notice. |
| Story mode narration | Captions plus **AI voice** (Gemini, pre-generated, the same voice as the agent). |
| Inventory sync | To the simulated Tekion ARC / DMS. We say so on screen and in the docs. |
| Office-screen translation | Stays English. The phone apps and customer page are EN/ES/HI. |
| Lot photo damage detection | Stretch only. |

## 1. Principles (so it doesn't turn into a mess)

1. **One engine, three doors.** Lot findings, walk-ins and parts shortages all become the same things: RO lines, parts checks, plans and actions. There are no parallel data models and no second scheduler.
2. **One design system.** New screens reuse the existing tokens, components, AI gradient rule and states. A new screen must look like it was always there.
3. **Every seat has a clear home and a clear next step.** Nothing important is more than two clicks (or one sentence) away.
4. **Nothing runs without the rules.** Autonomous agents act through store policy, every action is explained and audited, and undo works where it can.
5. **Honest numbers.** Anything measured says how. Anything simulated says so.

## 2. Information architecture (after v3)

**Office app (`/app`), grouped navigation rail:**

| Group | Screens |
|---|---|
| Operate | **Control Tower** (board, radar, inbox: the dispatcher's screen) · **Parts Desk** · **Lot** (new) |
| Network | **Network** (map, transfers, trips) |
| Learn | **Impact** · **Insights** |
| Govern | **Policies** · **Audit** |

**Always available in the top bar:**
- **Agents** (new): what each autonomous agent did, why, and undo.
- **Search** (⌘K): ROs, parts, stock numbers, VINs, technicians, screens and commands.
- **Help** (new): the tour, story mode, shortcuts, about.
- Notifications, the clock and **Ask PartsPilot**.

**Phone apps:** `/tech` (technician), `/lot` (new, lot & recon associate), `/status` (customer).

**Public:** `/` (landing, with "Watch the story" and "Launch the demo") and `/start` (choose a seat, take the tour or watch the story).

**Seats:**

| Seat | Persona | Role | Home |
|---|---|---|---|
| Service manager | Alex Rivera | service_manager | Control Tower |
| Parts manager (Northgate) | Nora Chen | parts_manager | Parts Desk |
| Advisor | Sam Patel | advisor | Control Tower |
| Technician | Maria Gonzalez (also Ravi Menon, EV) | technician | /tech |
| **Lot & recon** | **Jordan Lee** | **lot_associate** (new) | **/lot** |
| Customer | Elena | customer | /status |

## 3. Phases

Each phase ends with tests, CI green, a review of the screenshots, and a commit.

### Phase A: Product shell and navigation
- **A1. Grouped navigation rail** (Operate / Network / Learn / Govern) with labels on hover and the active state. The mobile drawer gets the same groups.
- **A2. Search everywhere (⌘K):** ROs, parts, technicians and screens today; lot vehicles once Phase C lands; plus recent items. Backed by `GET /api/search?q=` (staff, own store first, scrubbed).
- **A3. Help menu:** tour, story mode, keyboard shortcuts (`?`), "What is PartsPilot".
- **A4. Robust states:**
  - a route error boundary with a friendly recovery;
  - a reconnecting banner when the live socket drops;
  - consistent empty, loading and error states across pages.
- **A5. Installable phone apps:** a web app manifest (icons, theme) for `/tech` and `/lot`.

**Acceptance:** every screen is reachable within two clicks or one ⌘K query; no dead ends.

### Phase B: Dispatch orchestrator (use case 1)
- **B1. Shared dispatch logic** (`engine/dispatch.py`). The re-plan triggers, the worth-it test and the plan cost move here from the headless Copilot policy, unchanged, so the Monte Carlo and the live agent run the same brain.
- **B2. Dispatcher agent** (live, per session):
  - **Trigger.** It watches the world's event stream. On a disruption (walk-in, no-show, tech out, ETA slip, empty bin, finding on the lift, early finish) it waits out a short debounce, then re-plans off the event loop.
  - **Classify.** It sorts the plan's changes:
    - *internal*: bay or tech swaps, starts within 30 min, backlog fills;
    - *customer-visible*: a promise or arrival-relevant start moves, or a waiting customer is affected.
  - **Apply.** Through policy: Auto applies internal-only plans within guardrails (at most N moves, no promise made worse); otherwise it drafts a card.
  - **Record.** Audited as "Dispatcher agent", with a plain reason ("Tom went home sick: 3 jobs moved, all promises kept") and undo.
  - **Pause.** It stops while a person is reviewing a plan.
- **B3. Guardrails on the Policies page:** dispatcher mode (off / suggest / auto), max automatic moves, "never move a waiting customer", quiet period.
- **B4. Walk-in and same-day booking:**
  - **Quote first.** `POST /api/stores/{id}/intake/quote` takes a vehicle, a concern (op codes, or words matched to op codes), waiting or drop-off, and an arrival time. It returns 2–3 options (soonest, least disruption), each with bay, tech, start, promise time and parts status per line (on the shelf / transfer ETA / order ETA).
  - **Then book.** `POST .../intake/book` raises the same `WALK_IN` / `APPOINTMENT_BOOKED` events ARC would, and the dispatcher folds the job in.
  - **UI.** A "New walk-in" sheet in the Control Tower.
  - **Agent.** A `quote_visit` tool, so voice or chat works: "Walk-in, 2019 Camry, brakes grinding, customer waiting" → options read back → "confirm" books it.
- **B5. Agents panel** (top bar):
  - **The agents:** Parts agent (detect and source), Dispatcher agent, store agents (Northgate, Westside: negotiation), Comms agent (drafts texts) and Count agent (shelf counts).
  - **Per agent:** what it watches, what it may do under this store's policy, and its latest actions with reasons, links and undo.
- **Acceptance:**
  - A no-show, tech-out or walk-in at Auto produces an explained re-plan with no clicks, and undo restores the schedule.
  - A walk-in quote names a promise time that the plan then keeps.
  - Monte Carlo results are unchanged (same seeds, same numbers).

#### Phase B as built
- **One brain.** `app/engine/dispatch.py` holds the trigger signature, the worth-it test, the day cost and the "would a customer notice" check. The headless Copilot imports it. On seeds 1000–1011, before and after, the Monte Carlo output is byte-identical, and a test pins seed 1000.
- **The Dispatcher agent** (`app/agent/dispatcher.py`) subscribes to the session's live stream.
  - It debounces bursts, so a walk-in and a no-show a second apart become one re-plan.
  - It solves off the event loop.
  - It counts **job moves** separately from **backlog fills**. Recon placed into idle time moves nobody's plan, so it isn't counted against the limit.
  - Anything it moves starts at least 10 minutes out, so people hear about it and undo still works.
  - On the demo day:
    - **Applied on its own:** no-show, walk-in, empty bin, inspection finding.
    - **Card:** tech out (waiting customers would be delayed), vendor slip, backorder.
  - Approving a stale card re-plans first and applies what is true now.
  - It holds off while a person reviews their own plan.
  - It asks first for 15 minutes after a person changed the schedule (including an undo).
- **Guardrails** live in `StorePolicy.dispatch`:
  - mode off / suggest / auto;
  - max moves;
  - "never delay a waiting customer without asking";
  - a quiet period.
  - The old "Re-plans ≤ 3 changes" tier rule was removed, so re-plans have one set of limits. Older clients that omit `dispatch` keep the current guardrails.
- **Fixed on the way:**
  1. A plan applied by policy (not by a person) used to approve its own parts orders. Its picks now go through the store's rules like any other draft.
  2. Live re-plans used to read the world from a worker thread. The problem is now built on the loop, and at most two solves run at once.
- **Walk-in intake** (`app/engine/intake.py`, `/api/stores/{id}/intake/quote` and `/book`):
  - Concerns are read as op codes, and each part is on the shelf, a transfer or an order, with an ETA.
  - Slots are *least disruption* (nobody moves) and *soonest* (backlog yields).
  - Booking re-checks the quote and raises the same `WALK_IN` / `APPOINTMENT_BOOKED` event ARC would.
  - The agent's `quote_visit` tool, the offline engine (EN/ES/HI) and a spoken "confirm" (kind `booking`) all book through the same code. The eval is now 64/64.
- **UI:**
  - a "New walk-in" sheet in the Control Tower (also from ⌘K);
  - an **Agents** panel in the top bar, covering parts, dispatcher, comms, count and store agents, with what each may do under policy, recent actions and undo;
  - the dispatcher guardrails on Policies;
  - a booking card in chat;
  - the audit log and action rows label "Dispatcher · auto".

### Phase C: Lot walk (use case 3)
- **C1. Lot inventory** (generated with its own seeded RNG, so the existing demo day is untouched):
  - About 70 units at Downtown (new, used and customer cars in the service lot).
  - Each unit has a stock number, VIN, year, make, model, colour, status (front line / needs recon / in recon / hold / sold), zone/row/spot, last seen, condition notes and a link to its recon RO.
  - Zones: New (A), Used (B), Service lot (S).
- **C2. `LOT_UPDATE` event:**
  - It updates the location and condition, records "seen".
  - Recon findings become a **recon RO** (internal, flex) with lines mapped onto existing op codes, plus labour-only recon where there are no parts.
  - It reserves parts, so the detector and the shortage resolver see them. The dispatcher can then fill idle bays with it.
- **C3. Lot & recon seat (Jordan Lee).** Agent tools for the role: `find_vehicle`, `log_lot_update` (confirmable: read back, then "confirm" by voice or tap) and `lot_summary`. The spoken-confirm gate gains a `lot` kind with the same rules.
- **C4. Lot app** (`/lot`, phone-first, EN/ES/HI):
  - a big hold-to-talk "Log a walk";
  - find a car;
  - a lot map (zones → rows → spots);
  - a vehicle sheet (condition, history, recon status);
  - a "not seen in 7+ days" audit list;
  - recent updates.
  - A typed form is always available as the fallback.
- **C5. Lot screen (office):**
  - a desktop lot map with filters;
  - the recon pipeline (needs recon → in recon → front line) with aging days;
  - each recon job links to its RO on the board.
- **Acceptance:** one spoken lot update moves the car, creates its recon RO, shows its parts status, and lets the dispatcher place it in an idle bay. This runs end to end in a test.

#### Phase C as built
- **Lot** (`app/data/lot.py`, `app/domain/lot.py`):
  - 51 new and used units at Downtown, generated after the demo day from their own RNG. A test builds the day with and without the lot and finds the repair orders, stock, reservations, drafts and risks identical.
  - Service-lot cars are derived from today's checked-in ROs, which brings the lot to about 57 at 7:45.
  - The units already in today's recon and delivery queues (U1021–U1023, N3301–N3303) are linked to their ROs.
  - Three cars haven't been seen in 7+ days, so the walk has something to find.
- **`LOT_UPDATE`** (`app/sim/lot_handlers.py`):
  - marks the car seen and moves it (a taken spot is refused);
  - notes body-shop items;
  - turns findings into a flex, internal-pay recon RO (I-2001 onward) on existing op codes only. A second finding on the same car joins the same job.
- **Findings** are read in EN/ES/HI ("limpiaparabrisas", "वाइपर" …).
- **Parts status** is honest: "on the shelf (held once the job has a bay)", "coming from Northgate, 10:40 AM", or the waiting draft by name.
- **Seat:** Jordan Lee, Lot & Recon (`lot_associate`).
  - The seat has the lot tools, chat and voice, and nothing from the office.
  - Office staff can view lots across the group; only the store's own staff can log updates.
- **Agent:**
  - `find_vehicle`, `log_lot_update` (a confirm card; spoken confirm kind `lot`) and `lot_summary`;
  - offline intents in three languages, checked before RO numbers;
  - five eval cases (69/69 offline);
  - the tool result says plainly that nothing is logged before the confirm.
- **UI:**
  - `/lot` phone app (EN/ES/HI): hold-to-talk "Log a car", find a car, "not seen in 7+ days", "needs work", the lot map and the walk log. A car sheet offers "Seen here", "Needs work" (with chips in the user's language) and "Moved".
  - Office **Lot** screen (Operate, `G L`):
    - a stage-tinted map with filters;
    - KPIs, including what the recon queue costs per day;
    - the recon pipeline, linked to the board;
    - the walk log.
  - ⌘K finds cars by stock number, VIN or description.
- **Acceptance test:** one spoken update moves U2404, creates recon RO I-2001 with its parts checked, and the dispatcher puts it into an idle bay on its own.

### Phase D: First-time experience and story mode
- **D1. Tour engine** (built in-house, on our design system):
  - spotlight on real elements (`data-tour`), with next, back, skip and progress;
  - remembers per seat, and can be restarted from Help;
  - offered on first entry ("Take a 1-minute tour?", Start or Skip), with 5–8 steps per seat.
- **D2. Story mode** ("Watch the story", from the landing page, start page and Help):
  - **Playback.** The app plays the full day itself in about 4 minutes, in chapters (Morning brief → Caught at booking → Store-to-store → Re-plan → Finding on the lift → Customer's choice → Lot walk → End of day).
  - **Deterministic.** It drives the real API (switch seat, fire the day's events, jump the clock, approve).
  - **Agent turns.** Shown through the offline engine, so it never depends on a live model.
  - **Controls.** A director bar with captions, play/pause, next, skip chapter and exit (back to the same state, explorable).
- **D3. Narration:**
  - Each caption is pre-generated as audio with Gemini (voice "Kore"), checked against its transcript, and stored as small `.m4a` files.
  - It plays with the captions and can be muted.
  - A browser voice is the fallback if the files are missing.
- **D4. Video:** Playwright records story mode at 1440×900. The narration is muxed in with a bundled static ffmpeg (`imageio-ffmpeg`, dev-only) → `docs/media/partspilot-story.mp4`.
- **Acceptance:** story mode runs start to finish unattended, deterministically, in light and dark themes, and is also the end-to-end test.

#### Phase D as built
- **Tour** (`features/tour/`):
  - It is in-house, built on the design system: a spotlight on `data-tour` targets with Back / Next / Skip, progress dots and arrow keys.
  - Each seat gets its own tour: 8 steps for the manager and advisor, 5 for parts, 3 each for the technician and the lot associate, 2 for the customer.
  - It is offered once per seat ("New here?" with Take the tour / Skip) and can be restarted from Help. Finished and skipped tours are remembered on the device.
- **Story mode** (`features/story/`):
  - **Length:** 19 steps in 9 chapters, about 3 minutes narrated.
  - **How it runs:**
    - It starts a fresh seed-42 session, drives the real API and presses the same buttons a person would.
    - Agent turns use the offline engine (`offline: true` on `/api/agent/turn`).
    - Seat switches go through a data-free "Now in the seat of …" title card, so no screen ever fetches as the wrong seat.
  - **Director bar:** chapter progress, the current seat, play/pause (Space), next (→), skip chapter, mute, and exit (Esc). Exiting leaves the day as it is, ready to explore.
  - **Where it starts:** the landing page, the start page and Help.
  - **Toasts** move to the top while it plays.
  - **Bugs found and fixed while building it:**
    - The gradient ring painted over what it highlighted.
    - Seat switches refetched with the other seat's token. The same window existed in the persona menu, now fixed too.
- **Narration** (`backend/scripts/story_voice.py`, `make story-voice`):
  - Each caption is recorded with Gemini Live in the agent's own voice ("Kore"). Dead air is trimmed, and the transcript is checked letter by letter against the caption, with a retake if it drifts.
  - All 19 clips match exactly: 157 s of audio, 1.4 MB of AAC.
  - A frontend test fails if a caption changes without being re-recorded.
  - A browser voice reads any missing clip.
- **Video** (`frontend/scripts/story-video.mjs`, `make story-video`):
  - Playwright records story mode at 1440×900. Each clip's start time is logged, and the bundled ffmpeg (`imageio-ffmpeg`, dev only) lays the voice track at exactly those moments.
  - Output: `docs/media/partspilot-story.mp4`, 3:13, 6.5 MB.

### Phase E: M10 hardening (no deploy)
- **E1. End-to-end tests** (Playwright test runner, `make e2e`):
  - landing and start;
  - the manager flow (booking → transfer → plan → undo);
  - walk-in intake;
  - the technician flow (start, scan, report);
  - the customer flow (approve, loaner);
  - the lot walk;
  - agents and undo;
  - story mode, as a regression test.
- **E2. Accessibility:** an axe scan of every screen in both themes, with zero serious or critical issues; keyboard paths for every action; visible focus; reduced motion respected.
- **E3. Responsive:** 1440, 1024 and 390 for every screen. Office screens stay usable on a tablet; phone screens are polished.
- **E4. Load:** 5 parallel sessions running typical flows (board, plan, agent offline turns, dispatcher). Measure p50/p95, and add a solver concurrency cap so solves queue instead of starving the event loop.
- **E5. Security:**
  - Security headers (`X-Content-Type-Options`, `Referrer-Policy`, `frame-ancestors` / `X-Frame-Options`, and a CSP for the built frontend).
  - A rate limit on session creation.
  - Session-isolation tests (one sandbox's token can't read another's).
  - A dependency audit (pip-audit, npm audit), with results recorded.
  - The builder-security sweep: every bind loopback, every route gated or intentionally public.
- **E6. Packaging (not deployed):**
  - a backend Dockerfile and a frontend static build;
  - a compose file that publishes to 127.0.0.1 only;
  - env templates with fail-fast secret references.

#### Phase E as built
The details and measured numbers are in [HARDENING.md](HARDENING.md).
- **E1:** `make e2e` runs Playwright on its own loopback servers, with no LLM key, so the offline engine answers. It covers:
  - landing → seat;
  - the manager flow (booking → transfer → re-plan → undo);
  - walk-in quote and booking;
  - the technician finding;
  - the customer approving from their phone;
  - the lot walk;
  - the dispatcher and Agents undo;
  - the full story as a regression test.

  CI runs it as a third job.
- **E2:** axe (WCAG 2.1 A/AA) on 13 screens in both themes, with zero serious or critical issues. Faint text and the light status colours were raised to 4.5:1, the timeline's ARIA grid was fixed, two dropdowns were named, and reduced motion now covers JavaScript animations.
- **E3:** no sideways scrolling at 1440 and 1024 (every screen), nor at 390 (landing, start and the three phone apps).
- **E4:** `make load` runs 5 sessions × 3 rounds with no errors. The event-loop probe has a 7 ms p95. Solves queue behind the two-at-a-time cap: p50 6.0 s, p95 9.0 s.
- **E5:**
  - security headers on every response;
  - an enforcing CSP on the packaged app (hashed inline script), with 0 violations across a browser pass;
  - a rate limit on session creation;
  - the static files are traversal-proof;
  - isolation tests, including a forged token being refused and one sandbox's changes never showing in another;
  - pip-audit and npm audit are clean;
  - the sweep found only loopback binds.
- **E6:** `Dockerfile` and `compose.yaml` publish on `127.0.0.1` only, with a read-only filesystem, all capabilities dropped and no credential in any file. There is an env template and a `.dockerignore`. The image itself was not built, because Docker isn't installed here.

### Phase F: Documentation and story (M11)
- **README:** what it is, a 60-second quick start, a feature tour with screenshots, architecture, results and method, the eval, honesty notes, and the repo map.
- **docs:** ARCHITECTURE.md, JUDGE_FAQ.md, and DEMO_SCRIPT.md (matching story mode).
- **Deck content:** slide-by-slide text with the real screenshots and numbers, plus the story-mode video.

#### Phase F as built
- **README:** what it is, the measured results table, a 60-second start, the seven seats, what it does, the agent, trust, and the repo map. It uses real screenshots from `docs/media/`, and every number is taken from the reports.
- **[ARCHITECTURE.md](ARCHITECTURE.md):** a diagram, the event-sourced world, the engines, the agents, voice, the frontend, the measurement and the security model.
- **[JUDGE_FAQ.md](JUDGE_FAQ.md):** the hard questions, each with where to check the answer.
- **[DEMO_SCRIPT.md](DEMO_SCRIPT.md):** the nine chapters with exact click paths and lines, extras, and fallbacks.
- **[DECK.md](DECK.md):** twelve slides of copy, visuals and talk track, with the source of every number.
- **The eval** was re-run against the live models and offline: 69/69 in all three languages.

## 4. Risks and how we handle them

| Risk | Mitigation |
|---|---|
| Scope makes the app feel busy | Grouped navigation, one home per seat, the Agents panel instead of scattered feeds; new modules reuse existing screens where they can |
| The autonomous dispatcher surprises people | Internal-only moves in Auto, guardrails visible on Policies, every move explained in Agents with undo; a pause while a person reviews a plan |
| Monte Carlo drift | The headless policy keeps its exact logic (B1 moves code, not behaviour); a test pins the seed-1000 results |
| Lot data perturbs the demo day | A separate RNG stream; tests pin the demo day's key facts (RO 4485 short on pads, RO 4460 water pump) |
| Story mode is flaky | Deterministic engine steps plus the offline agent; it is also the end-to-end test |
| Voice clip generation varies | Each clip's transcript is checked against its text and regenerated if it differs; a browser-voice fallback covers the rest |
