# T1 PartsPilot
### The Service Parts Shortage Resolver Agent for Tekion ARC

**One-line pitch:** PartsPilot is a T1 agent that catches a repair order *before* it stalls on a missing part, sources that part across the dealer group and the wider Tekion network in real time, and re-sequences the service schedule so the bay keeps earning instead of sitting idle.

---

## 1. Executive Summary

In fixed operations, an idle service bay is pure margin bleeding out in real time. A technician opens a repair order, discovers the part isn't on the shelf, and the job stops. Today that triggers a slow, manual scramble: phone calls to sister stores, a vendor portal check, a customer call to reschedule, and a bay that earns nothing until someone untangles it.

PartsPilot turns that reactive scramble into an autonomous, proactive workflow. It does three things no manual process can do at speed:

1. **Predicts the shortage early** — at appointment booking and RO creation, not when the hood is already up.
2. **Sources the part across a liquidity network** — the dealer's own shelf, sister stores in the group, and (opt-in) the broader Tekion dealer network and vendor stock, ranked by cost, speed, and reliability.
3. **Re-sequences the bay** — treats "keep the bay productive" as a scheduling optimization across technicians, bays, loaners, and customer promise times, then proposes the new plan for one-click approval.

Because Tekion ARC already runs Sales, Service, **Parts**, F&I, and Accounting on one real-time data model, and because T1 already does "Ask → Decide → Act," PartsPilot is not a bolt-on integration project. It is a native agent on infrastructure Tekion already owns. **That is the core reason this is a Tekion idea and hard for CDK, Reynolds, or Dealertrack to copy.**

---

## 2. The Problem

### 2.1 What actually happens today
A repair order stalls the moment a required part is unavailable. The typical failure path:

- Technician pulls the job, goes to the shelf, part isn't there (wrong forecast, backorder, or it was consumed by another RO).
- The job is set aside. The bay either sits empty or the tech starts fishing for *any* other job they can do, which is ad hoc and rarely optimal.
- A parts clerk starts calling sister stores and checking vendor portals one by one.
- A service advisor calls the customer to reschedule, which risks a CSI (customer satisfaction) hit and sometimes a lost RO.
- Nobody re-plans the day's schedule holistically, so the disruption cascades into later appointments.

### 2.2 Why it's expensive
Fixed ops (service + parts) is the dealership's profit engine. It is a minority of revenue but a large share of total gross profit, and service labor carries high margin. Every hour a bay is idle is unrecoverable labor capacity — you can't sell yesterday's bay-hour tomorrow.

*Illustrative economics (assumptions in Appendix A):*
- Effective labor rate: **~$180/bay-hour**, labor gross margin **~65–75%**.
- A single parts-driven stall commonly idles a bay for **1–3 hours** before work resumes or the day is salvaged.
- A mid-size store with **12 bays** seeing even **2–3 parts stalls/day** can lose **$300K–$600K+ in annual labor gross profit** to idle time, before counting CSI damage, comebacks, and lost upsell.

### 2.3 Why existing tooling doesn't solve it
- **DMS parts modules show *your* stock, reactively.** They tell you the part is missing; they don't source it or re-plan your day.
- **Sister-store lookups are manual and group-bounded.** A clerk can call the store across town, but there's no live, ranked view and no reach beyond the group.
- **Scheduling and parts are separate systems in legacy DMS.** The shortage and the re-sequencing decision live in different tools owned by different people, so no one optimizes the whole.
- **It's reactive by design.** The problem is discovered at the worst possible moment: after the bay is already committed.

---

## 3. The Solution: PartsPilot

PartsPilot is an autonomous agent inside T1 that runs a continuous **Detect → Source → Re-sequence → Act** loop, with the human (service manager / advisor) kept in control at the decision point.

### 3.1 The three moves

**Move 1 — Detect early (shift-left).**
PartsPilot doesn't wait for the technician to find an empty shelf. It evaluates parts availability against required parts at three checkpoints:
- **At online booking / appointment creation** — using the service type, VIN, and known job templates to forecast required parts.
- **At RO creation / write-up** — confirming the specific parts against live inventory.
- **Continuously on open ROs** — watching for parts consumed by competing ROs, backorder status changes, and vendor ETA slips.

When projected availability won't meet the promised time, it raises a flagged risk *before* the bay is committed.

**Move 2 — Source across a liquidity network (the moat).**
When a part is short, PartsPilot searches, in order of a configurable cost/speed/reliability score:
1. The store's own shelf and already-on-order stock.
2. **Sister stores** in the dealer group (same ARC tenant group).
3. **The opt-in Tekion Parts Network** — real-time availability across participating nearby Tekion dealers, same OEM/brand.
4. **Vendor and OEM stock** via integrated parts ordering, with live ETA.

It returns a ranked set of sourcing options with landed cost, availability time, and a confidence score, instead of a clerk making ten phone calls.

**Move 3 — Re-sequence the bay (the intelligence).**
Finding the part is necessary but not sufficient — the win is *keeping the bay earning*. PartsPilot solves this as a constrained scheduling problem over:
- Open and upcoming ROs and their parts readiness,
- Technician skills/certifications and flat-rate times,
- Bay availability and equipment (alignment rack, EV-certified bay, etc.),
- Customer promise times, waiters vs. drop-offs, and loaner availability,
- Warranty vs. customer-pay vs. internal priority.

It proposes a re-ordered plan, e.g., "Pull RO #4471 forward into Bay 3 now (all parts on shelf, tech certified); the part for #4460 arrives from Northgate store at 1:15 PM, slot it into Bay 3 at 1:30; notify the #4460 customer of the 45-min adjustment with a loaner offer." All in one approve/modify card.

### 3.2 Human-in-the-loop by default
PartsPilot proposes; the service manager approves. Autonomy is tiered and configurable:
- **Advise** (default): surfaces the plan and sourcing options for one-click approval.
- **Assist**: auto-executes low-risk actions (internal parts transfer request, draft customer text) and asks approval for the rest.
- **Auto**: for pre-approved policies (e.g., "auto-transfer any in-group part under $X within 20 miles"), executes and logs.

This mirrors T1's governed "Act" model and keeps the agent trustworthy and ISO 42001-aligned.

---

## 4. What Makes This the Winning Version (Differentiation)

Many teams will build "find the part, reschedule the job." Here is where PartsPilot wins:

| Obvious version | PartsPilot |
|---|---|
| Reacts when the tech finds an empty shelf | **Predicts** at booking and write-up, before the bay is committed |
| Checks sister stores by phone/manual lookup | **Tekion Parts Liquidity Network** — live, ranked, reaches beyond the group |
| Reschedules the single stalled job | **Re-sequences the whole bay** as an optimization problem |
| A standalone tool bolted onto the DMS | A **native T1 agent** on ARC's one data model and governance |
| Saves the dealer time | Also **creates a new revenue line and data moat for Tekion** (Section 7) |

The defensible core is the combination: **predictive detection + network-wide liquidity + schedule optimization + native platform**. Any one of these alone is a feature. Together they are a product only Tekion is positioned to ship.

---

## 5. How It Works (Architecture)

PartsPilot is structured as a classic agent loop on top of ARC data and T1 action APIs.

**Perception / data inputs (already in ARC):**
- Repair orders, service appointments, job/operation templates, VIN decode.
- Live parts inventory, on-order status, vendor/OEM catalog and ETAs.
- Technician roster, skills, certifications, flat-rate/labor-time guides.
- Bay and equipment availability, loaner fleet status.
- Customer promise times, contact preferences, CSI history.

**Reasoning core:**
- **Shortage forecaster** — maps service type/VIN → probable required parts; scores availability vs. promise time.
- **Sourcing ranker** — scores each sourcing option on landed cost, ETA, reliability, distance.
- **Schedule optimizer** — constrained optimization (jobs × techs × bays × parts-ready-time) maximizing projected billable bay-hours while honoring promise times and priority rules. Starts as a transparent heuristic/greedy solver; upgradeable to a proper optimizer.
- **Policy/guardrail layer** — autonomy tier, spend limits, transfer rules, approval routing.

**Action (through T1 "Act" + ARC APIs):**
- Create internal parts transfer requests between stores.
- Place/adjust vendor or OEM parts orders.
- Propose and, on approval, commit the re-sequenced schedule.
- Draft and (on approval) send customer updates/loaner offers, tying into the Proactive Service Status Companion.

**Governance:** every recommendation and action is logged with its rationale and the data it used, satisfying auditability and the ISO 42001 posture ARC already advertises.

### 5.1 End-to-end walkthrough
> 7:50 AM — A customer books a brake job online for 11:00 AM. PartsPilot forecasts rotors + pads for that VIN, checks inventory, sees pads are short (consumed by an earlier RO), and the vendor truck arrives at 2:00 PM. It flags the appointment amber at booking.
>
> 8:05 AM — PartsPilot sources the pads: in stock at the Northgate sister store (8 miles, no cost, pickup by 10:30) ranks above the 2:00 PM vendor truck. It drafts an internal transfer request.
>
> 8:06 AM — The service manager sees one card: "Brake job 11:00 at risk (pads short). Recommended: transfer from Northgate, ready 10:30 — keeps the 11:00 slot. Alternative: vendor 2:00 PM, reschedule to 3:00." Manager taps **Approve transfer**.
>
> Meanwhile — PartsPilot notices Bay 3 will idle from 9:30–11:00 and pulls forward an oil-service RO whose parts are all on-shelf and whose tech is free. Bay 3 stays productive.
>
> Result: zero idle bay-time, promise time kept, no frantic phone calls, full audit trail.

---

## 6. Key Features

1. **Predictive shortage radar** — risk flags at booking, write-up, and on open ROs; color-coded, with the reason.
2. **Tekion Parts Liquidity Network** — opt-in, consent-governed, real-time cross-dealer parts availability with ranked sourcing.
3. **One-tap sourcing** — internal transfer requests and vendor/OEM orders generated with landed cost and ETA.
4. **Bay re-sequencing engine** — proposes an optimized daily plan that maximizes billable bay-hours; one-click apply or modify.
5. **Tiered autonomy (Advise / Assist / Auto)** — per-store policies and spend limits, manager-approved.
6. **Customer comms integration** — auto-drafted reschedule/loaner messages, feeding the Proactive Service Status Companion.
7. **Bay-idle analytics** — a fixed-ops dashboard: idle-hours recovered, dollars saved, fill-rate via network vs. vendor, top recurring shortage parts (feeds smarter stocking).
8. **T1-native conversational control** — "T1, what's at risk in service today and what did you already fix?"
9. **Closed-loop learning** — recurring shortages feed inventory/min-max stocking recommendations so the problem shrinks over time.
10. **Full audit trail & governance** — every action explained and logged.

---

## 7. Business Impact

### 7.1 For the dealer (the buyer)
- **Recovered labor gross profit** from reclaimed bay-hours — the headline number.
- **Higher parts fill rate and fewer reschedules**, which protects **CSI** and warranty timing.
- **Lower expedite/freight cost** by preferring in-network transfers over rush vendor orders.
- **Parts clerk and advisor time returned** — automates the phone-call scramble.
- **Fewer lost ROs** that walk when a job gets bumped.
- **Smarter stocking over time** from the recurring-shortage feedback loop.

*Illustrative:* recovering even **1 idle bay-hour/bay/week** at a 12-bay store (~$180 effective rate, ~70% margin) is on the order of **$80K–$100K/year in recovered gross profit per store** — before CSI, freight, and labor-time savings. (Appendix A.)

### 7.2 For Tekion (why this grows the business)
This is the part that makes the idea strategic, not just useful:

- **New revenue line — parts network take-rate.** Tekion can monetize in-network parts transfers/sales as a small transaction fee, turning its installed base into a parts marketplace. The more dealers on ARC, the more liquidity, the more valuable the network — a genuine network effect Tekion owns.
- **Premium fixed-ops module / seat upsell.** PartsPilot is a packageable add-on to the Service + Parts offering.
- **Data moat and stickiness.** Cross-dealer parts liquidity only works at scale on a single real-time platform. Every new ARC dealer makes the network better and raises switching costs. Legacy DMS vendors, stitched together from acquisitions, cannot replicate live cross-tenant liquidity easily.
- **Proof point for the T1 agent story.** A concrete, high-ROI agent that *acts* (not just chats) strengthens Tekion's AI-native positioning in every sales conversation.
- **Expansion wedge.** Shortage patterns feed inventory optimization, OEM parts-demand signals, and group-level fixed-ops benchmarking — adjacent products Tekion can grow into.

**Positioning line for judges:** *PartsPilot doesn't just save dealers money — it turns Tekion's single-platform scale into a parts liquidity network that competitors structurally can't match, and gives Tekion a new transactional revenue stream on top of subscriptions.*

---

## 8. Success Metrics (KPIs)

**Primary:** idle bay-hours recovered; recovered labor gross profit; parts fill rate (and % filled via network vs. vendor).
**Secondary:** % ROs flagged before stall; average time-to-source a short part; reschedule rate; CSI for affected ROs; expedite-freight cost avoided; advisor/clerk hours saved.
**Tekion-level:** network transaction volume and take-rate revenue; module attach rate; stores with the network enabled.

---

## 9. Trust, Guardrails, and Governance
- Human-in-the-loop by default; autonomy tiers are explicit and store-configurable.
- Spend and distance limits on any auto-executed sourcing.
- Cross-dealer visibility is **opt-in and consent-governed** — dealers choose what inventory to expose and to whom (group-only vs. network).
- Every recommendation shows its reasoning and the data behind it; all actions are logged and reversible where possible.
- Built to ARC's existing security and ISO 42001-aligned posture.

---

## 10. Hackathon MVP Scope (what we build to demo)
Keep the demo tight and real:
1. **Detect:** flag an RO/appointment at risk from live (or seeded) inventory vs. required parts.
2. **Source:** rank 2–3 sourcing options (own shelf → sister store → vendor) with cost and ETA.
3. **Re-sequence:** a heuristic optimizer that fills the idle bay window with a parts-ready job and outputs a new plan.
4. **Act (simulated):** generate the transfer request and a draft customer text; manager approves on one card.
5. **Dashboard:** idle-hours recovered and dollars saved for the day.

Scope the network to 2–3 mock stores; use the greedy scheduler (a full optimizer is roadmap, not MVP).

### Phased roadmap
- **Phase 1:** Predictive detection + sister-store sourcing + re-sequencing within a group.
- **Phase 2:** Opt-in Tekion Parts Network + vendor/OEM live ETA + tiered autonomy.
- **Phase 3:** Monetized network transactions + stocking optimization + fixed-ops benchmarking.

---

## 11. Risks & Mitigations
- **Inventory data accuracy** (shelf ≠ system) → confidence scoring, physical-pick confirmation, learn from misses.
- **Cross-dealer willingness to share** → opt-in, reciprocity benefits, and a transaction fee that rewards sellers.
- **Optimizer trust** → transparent reasoning, start in Advise mode, prove savings before enabling Auto.
- **Over-automation / customer friction** → promise-time and loaner guardrails; manager approval on anything customer-facing.
- **Competitive response** → the network effect compounds with ARC adoption, which is Tekion's lead to extend.

---

## 12. Demo Script (90 seconds for judges)
1. "Here's the service board at 8 AM. This 11:00 brake job just went amber — PartsPilot caught the pad shortage *at booking*, three hours before the tech would have." (Detect)
2. "It already found the pads at Northgate and ranked it over the 2 PM vendor truck." (Source)
3. "And it noticed Bay 3 was about to sit idle, so it pulled this oil service forward." Tap approve. "Transfer requested, customer texted, bay stays busy." (Re-sequence + Act)
4. "End of day: 4.5 idle bay-hours recovered, ~$560 in gross profit saved — at one store, on one day. Across every ARC dealer, that's a parts liquidity network only Tekion can build." (Impact)

---

## Appendix A — Assumptions behind the numbers
*All figures are illustrative for sizing, not Tekion data. Tune with real dealer benchmarks before any external claim.*
- Effective labor rate: ~$180/bay-hour (typical US range ~$120–$220).
- Labor gross margin: ~65–75%.
- Parts-stall frequency: ~2–3/day at a mid-size (12-bay) store.
- Idle duration per unmanaged stall: ~1–3 bay-hours.
- "1 recovered bay-hour/bay/week" example: 12 bays × 1 hr × ~50 wks × $180 × 70% ≈ **~$75K–$95K/store/year** recovered gross profit.
- Fixed ops contributes a disproportionate share of dealership total gross profit relative to its revenue share (well-established industry pattern; confirm with current NADA data for any published figure).
