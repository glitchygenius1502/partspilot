# PartsPilot, explained simply

This guide explains PartsPilot from the start: the problem we were given, what goes wrong in a real service department, what we built, and what every feature does. No background in car dealerships or AI is needed. Words that might be new are explained in the [glossary](#glossary) at the end.

---

## 1. The one-minute version

When a car comes in for repair, the mechanic needs the right parts. If a part isn't on the shelf, the job stops, the repair bay sits empty, the car is late, and every job after it slips too.

**PartsPilot spots the missing part early, finds it somewhere else, and rearranges the day so no bay sits idle. A person approves each step; PartsPilot does the legwork.**

**Try it:** [https://partspilot-0dza.onrender.com](https://partspilot-0dza.onrender.com/). Each visitor gets a private, simulated day. On the free hosting plan the first visit after a quiet spell takes about a minute to wake up.

In our simulation of 100 working days, it keeps 95% of promises to customers instead of 81%, cuts jobs stuck waiting for parts from about 4 or 5 a day to under 1, and earns one store about **₹2,665 more profit a day** (about ₹8 lakh a year).

---

## 2. The problem statement

**The event:** Tek-Qubit: Women of Impact 2026, run by Tekion. **Our team:** Team Twix (Lekhni Bakliwal and Mehak Verma, IIIT Kota).

**Theme 1** asks for AI agents that work inside Tekion's dealership platform. We chose:

| | Use case | What it asks for, in plain words | How we cover it |
|---|---|---|---|
| **Main** | **4. Service Parts Shortage Resolver Agent** | When a repair stalls because a part is missing, an agent should find the part and keep the work moving. | The heart of PartsPilot. Every screen, the story and the numbers lead with it. |
| Added | **1. Appointment & Dispatch Orchestrator** | Keep the day's schedule right when things change: walk-ins, no-shows, sick staff. | The **Dispatcher agent** and walk-in booking, built on the same engine. |
| Added | **3. Voice-first Lot Walk** | Let staff walking the car lot speak what they see, and turn it into work. | The **Lot app**: "U2404 needs wipers" becomes a repair job that PartsPilot plans. |

These aren't three separate apps. It's one engine with three doors in, because in a real dealership the problems are connected.

---

## 3. The problem in real life

### A typical bad morning

1. A mechanic (we call them **technicians**) starts a brake job.
2. They walk to the parts shelf. The last set of brake pads is gone: another job took it, or the shelf count was wrong.
3. The job stops. The **bay** (the lift and workspace) sits empty.
4. Someone phones the dealer's other stores, one by one, and checks supplier websites.
5. Someone calls the customer: "Your car will be late." The customer is annoyed.
6. Nobody re-plans the rest of the day, so later jobs slip too.

### Why it matters

- **Service is where dealers make their profit.** Labour is high-margin, and an empty bay-hour can never be sold again.
- **It's found too late.** Today the shortage is discovered at the shelf, after the car is already on the lift.
- **The tools are split up.** Parts and scheduling live in different systems run by different people, so nobody fixes the whole day.

In our "today's way" baseline day: **about 4 or 5 stalled jobs**, **47 minutes** to find each missing part, and only **81%** of promises kept.

---

## 4. Our idea

**Catch it early. Find it across the group. Re-plan around it. A person approves.**

1. **Detect:** check every job against the shelf when it's booked, when it's written up, when parts are picked, and every time a supplier's delivery time changes.
2. **Source:** look on our own shelf, at sister stores, at partner dealers and at suppliers, and rank the options by what each one really costs the business.
3. **Re-plan:** rearrange bays, technicians and parts together, so the day still works.
4. **Act safely:** do only what the store's rules allow, explain why, keep a log, and allow undo.

---

## 5. The demo world

Everything runs in a **simulated dealership**, so anyone can try it safely. All the data is made up.

- **Summit Auto Group** in Austin, Texas, with three stores: **Downtown** (the main one), **Northgate** and **Westside**. A fourth dealer, **Round Rock**, is an opt-in partner from outside the group.
- **Downtown today:** 12 bays, 8 technicians and 44 repair jobs.
- **Every visitor gets their own private copy of the day.** Nothing you do affects anyone else, and it resets when you leave.
- **A shop clock** runs the day from 7:45 AM. You can play it, pause it, speed it up or jump ahead.

### The seven seats

You pick who you are on the start page. Everyone shares the same day, and you can switch seats at any time without losing it.

| Seat | Person | Screen | Their job |
|---|---|---|---|
| Service manager | **Alex Rivera** | Control Tower (desktop) | Runs the shop floor: approves transfers, orders and texts, re-plans the day, books walk-ins. |
| Parts manager | **Nora Chen** (Northgate) | Parts Desk (desktop) | Answers part requests from the other stores and counts shelves. |
| Service advisor | **Sam Patel** | Control Tower (desktop) | Talks to customers; has the same tools as the manager. |
| Technician | **Maria Gonzalez** | Tech app (phone) | Does the repairs; sees the next job and where its parts are. |
| EV technician | **Ravi Menon** | Tech app (phone) | Same, for electric cars. |
| Lot & recon associate | **Jordan Lee** | Lot app (phone) | Walks the lot of cars for sale and reports what needs fixing. |
| Customer | **Elena** | Status page (phone) | Sees her car's progress and answers texts. |

---

## 6. Every feature

### A. Catching a shortage early (Detect)

- **Four checkpoints.** Every job is checked when it's **booked**, when it's **written up**, when its parts are **picked**, and whenever a **supplier's delivery time changes**.
- **Shortage radar.** A list on the Control Tower of jobs at risk. For each one it shows what's missing, why, when it's needed, and how much money is at stake.
- **Caught at booking.** A customer books brakes online for 11:00; the last pads are already promised to another job. PartsPilot flags it hours before the car arrives.
- **Shelves it doesn't trust.** Some bins' counts drift (the system says 1, the shelf has 0). PartsPilot knows which bins are unreliable and asks someone to count them before the job, through the **Count agent**.
- **Extra work it expects.** Cars of a certain age and mileage often need extra work once on the lift. PartsPilot learned how often from history and checks the likely parts too.
- **Late deliveries.** If a supplier's delivery slips, PartsPilot re-checks every job waiting on that part. If the car will now miss its promise, it says so right away.
- **Empty bin.** A technician can tap **Bin empty?** on a part. PartsPilot treats the bin as empty, starts finding the part elsewhere, and asks for a count.

### B. Finding the part (Source)

- **Every place a part can come from:**
  - our own shelf, or an approved newer version of the part (a **supersession**);
  - sister stores in the group;
  - opt-in partner dealers outside the group;
  - local suppliers and the carmaker's parts centre.
- **Ranked by real value, not just price.** Each option shows its landed cost, the parts profit, the cost of the delay, and an honest **ready-by time** (the time it's 80% likely to be here, not a best case).
- **Stores negotiate with each other.** When Downtown asks Northgate for a part, Northgate's own agent first checks that giving it away won't hurt its own jobs. It may offer fewer, or say no, and explains why.
- **The other store's manager decides** if the request is over their limit. Nora approves or declines on her Parts Desk, and both stores see a chat-style history of the request.
- **It takes a "no".** If a store declines, it isn't suggested again for that part. The next best option is drafted, and its card explains why it was chosen.
- **Aftermarket parts need the customer's OK.** If the best option isn't from the carmaker, the card says so, and approving it records that the customer agreed.
- **"What if?"** On any option you can ask "What if we use this instead?", and PartsPilot re-plans the day to show the difference.
- **Trips shared.** Transfers going the same way at the same time ride together. The Network page shows the kilometres and CO₂ saved.
- **Network lookup.** Type any part number to see who has it and how many they can spare. A button takes you to the job waiting on it.

### C. Re-planning the day (Re-sequence)

- **The optimizer.** A planning engine (Google's CP-SAT) arranges jobs, bays, technicians and part sources together. It respects skills (only certified techs work on EVs), equipment (the alignment rack, the EV bay), promise times, customers waiting in the lounge, and breaks.
- **Re-plan day.** One button proposes a better plan and shows what changes and what it recovers, such as "recovers 5h 25m of idle technician time". Approve it or discard it.
- **Move a job by hand.** Drag a job on the bay board. PartsPilot checks the move and re-plans around it. If the move breaks a promise, it says so and drafts a text to the customer.
- **The Dispatcher agent** watches the day and re-plans by itself when something changes:
  - a walk-in arrives, a customer doesn't show, a technician goes home;
  - extra work is found on a car, or a part runs late.

  **Moves no customer would notice** run automatically and can be undone. **Moves a customer would notice** become a card for a person, naming who would be affected. It never moves anything starting in the next 10 minutes. It pauses while a person is reviewing their own plan, and asks first for a while after a person changed the schedule.
- **Dispatcher settings** (on the Policies page):
  - **Off:** it does nothing.
  - **Suggest:** every re-plan becomes a card.
  - **Auto:** it acts on its own, within limits: how many jobs it may move at once (4 by default), and "never delay a customer who is waiting" without asking.
- **Walk-ins.** Type what the customer wants, in English, Spanish or Hindi ("cambio de aceite", "ब्रेक से आवाज़"). PartsPilot works out the jobs, checks the parts, finds a slot and gives a ready-by time it will keep. Choose **Soonest** or **Least disruption**, then **Book**.
- **Flex work.** Internal jobs, like getting a used car ready for sale, fill idle gaps so technicians aren't left waiting.

### D. Talking to customers

- **Texts in the customer's language:** English, Spanish or Hindi, from checked templates. Names and times are filled in from the repair order, and phone numbers are never shown.
- **A person always sends them.** Every text waits for approval, and you can edit the words first.
- **When a car will be late,** the text gives the new time and three choices: **keep waiting**, **a loaner car**, or **reschedule**.
- **When extra work is found,** the text explains it with the price, and the customer can approve or decline.
- **The customer's answer changes the plan.** A loaner means the job can move; a reschedule frees today's slot or moves the pickup to tomorrow.
- **A confirmation text** goes back straight away, such as "Thanks Elena. Your RAV4 will be ready for pickup at tomorrow 9:00 AM."
- **The customer's status page** shows progress (received, being worked on, waiting on a part, ready), an honest ready-by time, why it's waiting, the work list, and the messages, all in their language.

### E. Acting safely (governance)

- **Three levels of freedom** for each store:
  - **Advise:** PartsPilot only suggests.
  - **Assist** (the demo default): it drafts transfers, orders and texts for one-click approval.
  - **Auto:** it runs whatever fits the store's rules.
- **Rules** such as "transfers inside the group up to ₹5,000 within 30 km run on their own" or "vendor orders up to ₹4,000 run on their own". A rule can also block a kind of action outright. You can edit the limits, and **Try it** shows what the rules would decide for a sample action (its cost, distance and so on) before you save.
- **Every card says which rule decided it,** for example "Needs approval: over the ₹2,000 limit".
- **Audit log.** Every action, decision and change is recorded in a chain where each entry is locked to the one before (a SHA-256 hash). **Tamper test** edits an entry to show that the chain catches it.
- **Undo.** Transfers, orders and plans can be undone while that's still safe. If it's too late (the job already started), the Undo button disappears and the reason is shown.

### F. The agents

The **Agents** panel in the top bar shows what each one did and is allowed to do.

| Agent | What it does |
|---|---|
| **Parts agent** | Finds and drafts (or, in Auto, runs) transfers and orders. |
| **Dispatcher agent** | Keeps the schedule right when the day changes. |
| **Comms agent** | Writes customer texts in their language. |
| **Count agent** | Asks for shelf counts where bins can't be trusted. |
| **Store agents** | One per store; they negotiate transfers, each protecting its own day. |

### G. Ask PartsPilot (chat and voice)

- **Ask anything,** typed or spoken, in English, Spanish or Hindi: "What's at risk?", "Why is RO 4459 late?", "Who has 04465-06135?", "Text the customer about the delay on RO 4460".
- **Voice:** hold to talk, or go hands-free, and you can interrupt it. Uses Gemini Live.
- **Spoken confirm:** for anything that changes the shop, PartsPilot reads the change back and waits for you to say "confirm". The server checks it was really spoken.
- **It never acts alone.** A request that changes the shop only puts a card on screen for you to approve.
- **20 tools**, from "list what's at risk" to "quote this walk-in" and "log this car".
- **Privacy:** customers' names, phones and emails are removed before anything is sent to the AI model.
- **Works offline.** With no internet or no AI key, a built-in engine understands the same requests and answers them.
- **Tested:** 69 sample requests in three languages; the right tool is picked every time, both with the AI and offline.
- **For other AI agents:** the same tools are available over MCP, a standard way for AI agents to use tools. **Connect another agent** in the seat menu gives a ready-to-paste setup.

### H. The phone apps

**Tech app (Maria, Ravi)**
- **Now and next:** the current job, its time slot, and each part with its bin location and status (in the bin, picked, in hand, not here yet).
- **Scan a part** to confirm it's the right one.
- **Bin empty?** If the shelf is empty, one tap starts the shortage flow.
- **Report a problem**, hands-free: "RO 4460, the water pump is leaking". PartsPilot matches the work and parts, reads it back, and adds it after you say "confirm".
- **Start job / Finish job.**
- **Later today:** the rest of their jobs.

**Lot app (Jordan)**
- **The walk:** "U2404 needs wipers and a cabin filter" becomes a reconditioning job with its parts checked. The dispatcher puts it in an idle bay.
- **Find any car** by stock number, the end of its VIN, or "white RAV4".
- **Cars not seen in a week** are listed, so none go missing.
- **Mark a car** as seen, moved to a new spot, or **on hold** (sold, paperwork or damage review). You can also just say it: "U2410 is sold, put it on hold".

**Customer status page (Elena)**
- Progress, an honest ready-by time, why it's waiting, the work list, messages, one-tap answers, and the store's phone number. All in the customer's language.

**Every phone app** has a seat menu: switch seat in the same day, replay the tour, or start over. A language switch (EN / ES / HI) is in the header.

### I. The office screens

| Screen | What's on it |
|---|---|
| **Control Tower** | Numbers at the top (jobs at risk, idle bay-hours, profit at stake, promises at risk); the **shortage radar**; the **bay board** (every bay's day, with drag to move); the **inbox** of cards to approve; recent decisions with undo; the **Technicians** tab; **Re-plan day**, **New walk-in** and **Demo moments**. Click any job to see its details, parts, sourcing options, messages and history. |
| **Parts Desk** | Requests from other stores (approve or decline), what's going out and coming in, vendor orders, bins to count, and the network stock lookup. |
| **Lot** | A map of the lot, cars by stage (for sale, needs recon, in recon, waiting on parts, on hold), and what the reconditioning queue costs per day (about ₹3,600 at Downtown). |
| **Network** | A map of the stores and partners: who shares stock, transfers moving right now, parts that are short, trips shared, and kilometres and CO₂ saved. |
| **Impact** | Today's day played to closing twice, the old way and with PartsPilot; your session's real numbers so far; and the 100-day results. |
| **Insights** | What 60 days of simulated history teach: where shortages hit (a heatmap), how they used to get solved, parts to keep more of on the shelf, aging stock to move or return (both copy as a list), and the learned extra-work rates. |
| **Policies** | The store's level (Advise / Assist / Auto), its rules, the dispatcher's settings, and **Try it**. |
| **Audit** | The full log, with filters, the hash-chain check and the tamper test. |

**The Lot page, in plain words**

A dealership has two kinds of cars: **customers' cars** that come in for repair (that's the Control Tower), and **the dealer's own cars waiting to be sold**, parked outside on the **lot**.

Used cars the dealer buys usually need small fixes before anyone can buy them: new wipers, a filter, a clean. That fixing is called **recon** (short for reconditioning). **A car can't be sold until its recon is done**, and every day it waits costs the dealer money: about **₹3,600 a day** at Downtown (₹400 a car a day: interest on the car plus the value it loses while it waits).

The Lot page is the office's **map of those waiting cars**:

- **Each box is one car**, in the spot where it's parked. Row **A** is new cars, **B** is used cars, **S** is customers' cars here for repair today.
- **The colour shows how the car is doing.** Green: ready to sell. Yellow: needs fixing. Blue: its fixing job is booked. Red: waiting for a part. A small yellow dot: nobody has checked this car in a week.
- **The numbers at the top:** how many cars are ready to sell, how many are being fixed, what the waiting costs each day, which cars nobody has checked in a week, and sold cars waiting for their final check.
- **The list on the right** is each car's journey: problem found → fixing job booked → being fixed → ready to sell.

**Where PartsPilot comes in:** Jordan walks the lot with his phone and says what a car needs ("U2404 needs wipers and a cabin filter"), and it becomes a fixing job. Whenever a repair bay has a gap with no customer car in it, PartsPilot puts one of these lot cars there. The bay keeps earning, and the car goes on sale sooner.

### J. Getting around

- **Landing page:** what PartsPilot is, a live "without / with PartsPilot" board, and the results.
- **Start page:** pick a seat, **Continue your day** if one is running, or watch the story.
- **Story mode:** a 3-minute narrated tour of the whole day across all seven seats, played by the real app. You can pause, skip or stop anytime. It asks before replacing a day you're in.
- **Tours:** a one-minute guided tour for each seat, offered on the first visit and always available again from Help.
- **⌘K (search):** jump to any job, part, car, person or screen. Enter opens the best match.
- **Notifications (the bell):** approvals needed, actions taken, arrivals, broken promises, and the end-of-day summary. Clicking one takes you to the right place.
- **Keyboard shortcuts:** G then a letter to change screen; ? lists them all; ⌘J opens Ask.
- **Light and dark themes.** Every screen works in both.
- **The shop clock:** play, pause, speed (30× to 600×), step and jump. **Random disruptions** can be switched on.
- **Demo moments:** trigger any situation on demand. There are scripted ones, like the online brake booking, and surprises:
  - a delivery runs late, or the carmaker backorders a part;
  - a no-show, a walk-in, or a technician going home;
  - a part missing from its bin, or extra work found on a car.
- **End of day:** at closing, PartsPilot sums up the day (jobs finished, promises kept, what carries over to tomorrow), clears re-plan cards that no longer apply, and the dispatcher stops.
- **Errors are handled:** if the server isn't reachable, screens say so and offer **Try again** instead of showing empty data. Each seat only sees its own screens.

---

## 7. Proof that it works

### The numbers are measured, not guessed

We played each of **100 simulated service days twice**: once the way dealers work today and once with PartsPilot, with the same appointments, stock, surprises and people.

| One store, average day | Today's way | With PartsPilot |
|---|---|---|
| Promises kept | 81.4% | **95.1%** |
| Jobs stalled waiting for a part | 4.5 | **0.4** |
| Time from shortage to sourced | 47 min | **under 1 min** |
| Shortages caught before the bay | 2% | **87%** |
| Idle technician hours | 26.1 h | **22.2 h** |
| Jobs finished | 53.3 | **55.4** |
| Labour gross profit | ₹34,889 | **₹37,554** |

That's **+₹2,665 a day per store**, about **₹8 lakh a year**. PartsPilot came out ahead on 94 of 100 days and level on the other 6; it was never behind. Fast shipping costs about the same as today (about ₹230 a day either way). The trade-off we report: PartsPilot re-times about 4 customer jobs a day, and each one comes with a text a person sends.

Why these numbers are believable for India: labour at ₹1,200 an hour with a 60% margin (a typical authorised workshop), parts at Indian MRPs with about a 20% dealer margin, a two-wheeler runner at about ₹500 a trip, and an ordinary day where about 1 job in 12 hits a missing part. The gain is about 3.7 more paid hours a day across 8 technicians, roughly 8% more labour profit.

### It's built to be trusted

- **Tests:** 231 backend tests, 14 frontend tests, and 23 browser tests that click through every seat's main flow and play the full story.
- **Accessibility:** meets WCAG 2.1 AA, the standard for people using screen readers or keyboards, with zero serious issues on 13 screens in both themes. Respects reduced motion.
- **Security:** it only listens on the local machine by default, uses signed per-seat sessions and a strict browser security policy, and its dependencies are audited.
- **The AI never makes up a number.** Every time, cost and dollar figure comes from the engines; the AI explains, converses and writes.

---

## 8. How it fits Tekion

Tekion's platform for dealerships is called **ARC**. It already holds sales, service, parts and accounting together in one place.

- PartsPilot reads and writes **ARC-shaped events**, such as "appointment booked", "part received" or "transfer approved".
- **Today** a simulator stands in for ARC. **Tomorrow** a real ARC connection replaces it; the engines, agents and screens stay the same.
- That's why this is a Tekion product: parts, scheduling and customers already live in one system, so one agent can fix the whole day.

---

## 9. What's simulated, and what we'd build next

**Simulated:** the dealer group, its day, its stock and people; the ARC connection; customers' replies (on the status page, you are the customer).

**Real:** the engines, the optimizer, the agents, the rules and audit, the voice, and the measured results.

**Two known gaps,** left on purpose so the measured results stay comparable:
- RO 4485's technician, Daniel, has no seat in the demo, so nobody can scan its parts at the shelf.
- If a technician goes home in the middle of a job, that job stays with them. The plan moves their later jobs.

**Next steps:** a live ARC connection, real supplier delivery times, photo damage checks on the lot walk, planning across several days, and learning each store's own patterns as it runs.

---

## Glossary

| Word | Meaning |
|---|---|
| **Repair order (RO)** | One customer's job, with a number like RO 4460. |
| **Bay** | A workspace with a lift where a car is repaired. |
| **Technician (tech)** | The mechanic who does the repair. |
| **Service advisor** | The person at the front desk who talks to customers. |
| **Promise time** | When the customer was told the car would be ready. |
| **Waiter** | A customer waiting in the lounge, not dropping the car off. |
| **Loaner** | A car lent to the customer while theirs is repaired. |
| **Stall** | A job stopped because a part isn't there. |
| **Sister store** | Another store in the same dealer group. |
| **Supersession** | A newer part number that replaces an old one. |
| **Aftermarket** | A part not made by the carmaker. Customers must agree to it. |
| **Recon (reconditioning)** | Fixing a used car before it goes on sale. |
| **Phantom stock** | Parts the system thinks are on the shelf but aren't. |
| **P80 ready-by** | The time a part is 80% likely to have arrived: an honest estimate, not the best case. |
| **CP-SAT** | Google's planning engine, used to arrange jobs, bays and technicians. |
| **Monte Carlo** | Playing many simulated days to measure results fairly. |
| **Hash chain** | A log where each entry is locked to the one before, so any edit shows. |
| **MCP** | A standard way for AI agents to use another system's tools. |
| **ARC** | Tekion's dealership platform. |
