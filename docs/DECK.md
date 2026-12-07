# Deck: slide by slide

Twelve slides, about 7 minutes with the live demo (or 4 with the story video). Each slide gives the words for the slide, the visual, and what to say. Every number is measured; the sources are at the end.

---

### 1. Title
**PartsPilot**: keep every bay earning.
*The Service Parts Shortage Resolver for Tekion ARC.*
Team Twix: Lekhni Bakliwal, Mehak Verma · IIIT Kota · Tek-Qubit: Women of Impact 2026, Theme 1.
**Visual:** `docs/media/landing.png`, cropped to the hero.

### 2. The problem
**A missing part breaks the whole day.**
- A tech pulls the old pads, goes to the shelf, and the last set is gone.
- The bay sits idle while someone phones round. The car misses its promise, and so does every job after it.
- Today it's found at the pick. In our baseline day: **about 4 or 5 stalls**, **47 minutes** to source each part, **81%** of promises kept.

**Say:** "This happens every day in every service department, and it's found too late."

### 3. The idea
**Catch it early. Source it across the group. Re-plan around it. A person approves.**
1. **Detect** at booking, write-up and pick, and on every supplier ETA.
2. **Source:** shelf, sister stores, the partner network, vendors and the OEM, ranked by net value and P80 ready time.
3. **Re-plan:** bays, techs and parts together (CP-SAT).
4. **Act under policy:** Advise, Assist or Auto, explained, audited and undoable.

**Visual:** `control-tower.png`.

### 4. Live: caught at booking
**Visual:** the Control Tower, with the radar showing RO 4485 "Front brake pad set short · caught at booking" and the inbox showing the transfer from Northgate.
**Say:** "Hours before the bay. One click approves."

### 5. Agents, working for each store
**Visual:** `agents.png`.
- The **Parts agent** sources.
- The **Dispatcher agent** re-plans when the day changes.
- The **Comms agent** writes the customer's text.
- The **Count agent** checks bins it doesn't trust.
- The **Store agents** negotiate transfers, each protecting its own day.

**Say:** "Each agent can only do what this store's policy allows, and every action says which rule decided it."

### 6. Dispatch (use case 1)
**Visual:** `walk-in.png` beside `policies.png` (the dispatcher section).
- **No-show, walk-in, finding:** re-planned in seconds, with no clicks. No customer notices.
- **Tech out with someone waiting:** it becomes a card for a person.
- **Walk-in quote:** the work, the parts and a ready-by time the plan keeps.

### 7. The lot walk (use case 3)
**Visual:** `phone-lot.png` beside `lot.png`.
- "U2404 needs wipers and a cabin filter" → say confirm → a recon job with its parts checked.
- The dispatcher fills an idle bay with it.
- The recon queue costs this store about **₹3,600 a day**, and it's on screen.

### 8. Voice, in three languages
**Visual:** `phone-tech.png`, the technician's report.
- **Hands-free from the bay:** hold to talk, or go hands-free with barge-in.
- **A spoken "confirm":** checked by the server, read back first, never typed.
- **English, Spanish, Hindi:** 69 of 69 eval utterances get the right tool, live and offline.

### 9. The result
**+₹2,665 a day per store** (95% CI ₹2,336 to ₹2,994): about **₹8 lakh a year**.

| | Today | With PartsPilot |
|---|---|---|
| Promises kept | 81.4% | **95.1%** |
| Stalls a day | 4.5 | **0.4** |
| Time to source | 47 min | **<1 min** |
| Caught before the bay | 2% | **87%** |

Ahead on 94 of 100 simulated days, level on 6, never behind.
**Visual:** `impact.png`.
**Say:** "Computed, not assumed: every day is played twice on the same appointments, stock and surprises."

### 10. Built to be trusted
- **Policy:** Advise, Assist or Auto. Customer texts always wait for a person.
- **Audit:** a tamper-evident SHA-256 chain, with undo.
- **Privacy:** customer contact details never reach the model.
- **Quality:** 231 backend and 23 browser tests, and WCAG 2.1 AA with zero serious issues.
- **Security:** loopback only on a laptop, HTTPS behind Render's proxy when deployed, an enforcing CSP, and audited dependencies.

### 11. How it fits Tekion ARC
**One engine, three doors.** Every input is an ARC-shaped event, and every action goes back as one.
- **Diagram:** the mermaid flowchart in `ARCHITECTURE.md`.
- **Today:** a simulated ARC adapter.
- **Tomorrow:** swap in the real one. The engines, agents and UI stay.
- **For other agents:** the same tools over MCP.

### 12. Thank you
**PartsPilot**: the shortage resolver at the heart of the service drive.
**Try it live:** https://partspilot-0dza.onrender.com/
**Watch the story (3 min):** `docs/media/partspilot-story.mp4`.
Ask us anything; [JUDGE_FAQ.md](JUDGE_FAQ.md) has the hard questions.

---

**Sources for every number:**
- `backend/app/data/reports/impact_report.json`: the Monte Carlo, 100 days.
- `backend/app/data/reports/agent_eval.json`: the 69-case eval.
- `backend/app/data/reports/models.json`: learned rates.
- [HARDENING.md](HARDENING.md): tests, accessibility, security, load.
