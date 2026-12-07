# Judges' FAQ

Short answers to the questions we expect, each with where to check it.

**Try it yourself:** https://partspilot-0dza.onrender.com/. Pick a seat and you get your own private, simulated day. It's on a free hosting plan, so the first visit after a quiet spell takes about a minute to wake up.

### Is this real AI, or rules dressed up?

Both, each where it belongs.

- **Decisions with money and promises at stake** come from engines you can audit. A CP-SAT optimizer plans bays, technicians and parts sources together. Sourcing is ranked by net value with P80 ready times. Policy decides what may run.
- **The language model** understands people and explains decisions. It reads "brakes grinding, customer waiting" as the right work, picks the right tool in English, Spanish or Hindi, and talks it through by voice.
- **Learned rates.** Add-on likelihoods come from 60 days of history with a Beta-binomial model: holdout Brier 0.117 → 0.065 against the rule of thumb.

Check: [ARCHITECTURE.md](ARCHITECTURE.md), `backend/app/engine/`, `backend/app/learning/`.

### How do you know the numbers are real?

They're computed, not assumed. 100 synthetic service days were each played twice, on identical appointments, stock, surprises and people: once the way dealers work today, once with PartsPilot.

- **The result:** +₹2,665 a day per store (95% CI ₹2,336 to ₹2,994), about ₹8 lakh a year. PartsPilot was ahead on 94 of 100 days and level on 6, never behind.
- **The cost we report:** fast shipping costs about the same as today (about ₹230 a day); PartsPilot re-times about 4 customer jobs a day, each with a text a person sends.
- **Why it's believable for India:** labour at ₹1,200/h with a 60% margin, parts at Indian MRPs with about a 20% dealer margin, and about 1 job in 12 hitting a missing part. The gain is about 3.7 more paid hours a day across 8 technicians (about 8% more labour profit), not a new revenue stream.
- **Reproducible:** `uv run python -m app.sim.montecarlo` regenerates it, and a test pins seed 1000.

The Impact screen also replays *your* session's day both ways.

### What happens if the LLM is down, slow, or wrong?

- **Down or slow:** a fallback chain of models runs first. Below that, an offline engine answers the same intents itself in all three languages, so the app never stops.
- **Wrong:** a model can't change the shop. Every tool that would only puts a card on screen; a person taps it or says "confirm".
- **Spoken confirms:** the server checks that the change was read back first, that the answer came after the read-back, that it was really spoken (not typed), and that it uses a closed vocabulary.

Eval: 69 utterances, 100% right tool and arguments, live and offline (`backend/evals/utterances.yaml`).

### Does it ever act on its own?

Only within each store's policy, and you can see which rule decided every action.

- **Advise:** PartsPilot only recommends.
- **Assist** (the demo default): it drafts transfers, orders and texts for one-click approval.
- **Auto:** it runs what fits the store's rules, such as "transfers up to ₹5,000 within 30 km".
- **The Dispatcher agent** moves jobs on its own only when no customer would notice. A tech out that would delay someone waiting in the lounge becomes a card.

Customer texts always wait for a person. Everything is in a tamper-evident audit log, with undo.

### How does it fit Tekion ARC?

PartsPilot consumes and emits the events a DMS already has:
- `APPOINTMENT_BOOKED`, `RO_LINE_ADDED`, `PICK_SHORT`, `VENDOR_ETA_CHANGED`, `TECH_UNAVAILABLE`, `TRANSFER_*`, `LOT_UPDATE`, and so on;
- its own writes go back as events through the same path.

In this prototype `MockArc` stands in for ARC. A real integration replaces the adapter; the engines, agents and UI stay as they are.

### What about customer data?

- **Synthetic data only.** Nothing real is in the demo.
- **The model never sees contact details.** Names, phones and emails stay out of what it receives: tool results are scrubbed, and the customer is "the customer".
- **Each session is its own sandbox.** A token from one can't reach another, which is tested.
- **What the customer sees:** only their own repair order, never anything internal.

### Why use case 4, and how do 1 and 3 fit?

**Parts shortages are where a service day breaks.** A missing part stalls a bay, and a stalled bay breaks every promise after it.

- **Dispatch (use case 1)** is the same re-plan, run automatically when anything changes, and the same check at booking: will the parts be here for this slot?
- **The lot walk (use case 3)** turns what the lot associate says into recon jobs. The same parts check runs on them, and the same dispatcher fills idle bays with them.

All three run on one engine, with one data model.

### What happens when a promise is about to break?

The customer hears before the car is late, with choices, and a person approves the words.

- **A plan that runs late, or a supplier that slips:** the card says which promise breaks. The delay text is drafted at once with the customer's options: wait, a loaner, or reschedule.
- **The customer's answer:** they get a confirmation text. The plan, the status page and the bell all update.
- **A store says no:** it isn't asked again. The next source explains itself, and an aftermarket part needs the customer's yes, recorded on the RO.
- **Closing time:** the day sums itself up: promises kept, and what carries over to tomorrow.

### What's simulated, and what isn't?

**Simulated:**
- the dealer group, its day, its stock and its people;
- Tekion ARC (an adapter);
- customers' replies (on the status page, you are the customer).

**Real:**
- the engines, the optimizer, the agents, the policy and audit, and the voice;
- the measured results of the simulation.

The UI says "simulated" wherever it is.

### Will it scale?

- **The design:** sessions are independent, and solves are capped and queued so the server stays responsive.
- **Measured:** 5 parallel sessions running full flows, with no errors. The event loop's p95 was 7 ms while re-plans queued at about 6 s p50 (see [HARDENING.md](HARDENING.md)).
- **Production** would run one solver pool per region and horizontal API instances. Sessions become dealer tenants, with state in the DMS rather than in memory.

### Is it accessible and usable on a phone?

- **Accessibility:** WCAG 2.1 AA. Axe reports zero serious or critical issues on 13 screens in both themes, every action has a keyboard path, and reduced motion is respected.
- **Phones:** the technician, lot and customer apps are phone-first, in three languages.
- **The office:** it works on desktop and tablet.

### What would you build next?

- A live ARC connection.
- Photo damage detection on the lot walk.
- Multi-day planning (tomorrow's bookings checked tonight).
- Supplier APIs for real ETAs.
- Learning each store's own add-on and phantom-stock rates as it runs.
- Handing a job in progress to another technician when someone goes home (today the plan moves their later jobs).
