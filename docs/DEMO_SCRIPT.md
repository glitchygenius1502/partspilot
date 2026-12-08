# Demo script

Two ways to show PartsPilot: **press play** (story mode, 3 minutes, narrated) or **drive it live** (about 6 minutes, below). Both follow the same nine chapters.

## Before you start

- Run `make dev` and open http://127.0.0.1:5173. Use a 1440 × 900 window in dark theme.
- With `GEMINI_API_KEY` set, chat and voice use Gemini. Without it, the offline engine answers the same requests.
- Each seat from the start page is a fresh, private day. To reset, open the seat menu (bottom left) or ⌘K and choose **End session and start over**.
- **Backup:** if anything misbehaves live, press **Watch the story** on the start page, or play `docs/media/partspilot-story.mp4`.

## Live, chapter by chapter

| # | Seat | Do | Say |
|---|---|---|---|
| 1. Morning | **Alex Rivera** (press `1` on the start page) | Point at the **Shortage radar** and the board. | "7:45 at Downtown: 44 repair orders, 12 bays. PartsPilot has already checked every job against the shelf. Two are at risk, with the reason and what it costs." |
| 2. Caught at booking | Alex | **Demo moments** → *Online booking · 11:00 front brakes*. When RO 4485 appears on the radar, open it. | "A booking comes in. The last set of pads is promised to another job. We caught it at booking, hours before a bay is committed, and the drafted transfer is in the inbox." |
| | | In the inbox: **Approve request**. | "Assist mode: it does the legwork, a person approves. The card says which rule decided it." |
| 3. Store to store | Seat menu → **Nora Chen** | Parts Desk → the request → **Approve and send**. | "Northgate's own agent protects its day first, then spares one set. It's over Nora's ₹2,000 limit, so she signs off." |
| 4. The day changes | Back to **Alex** | **Demo moments** → *Customer no-show* (once: RO 4467 stays away). Wait a moment, then open **Agents** in the top bar. | "Nobody clicked anything. The dispatcher re-planned on its own, inside the guardrails: no customer notices, and idle bays fill with backlog. Here's why, and one click undoes it." |
| | | Optional: **Demo moments** → *Technician out*. | "A tech out would delay someone waiting in the lounge, so this one comes to us as a card." |
| 5. Found on the lift | **Maria Gonzalez** (phone view) | **Report a problem** → hold the mic: "RO 4460, the water pump is leaking" → say "confirm" (or tap **Add to RO 4460**). | "Hands-free from the bay. It matched the work and the parts, read it back, and only added it after she said confirm." |
| 6. Customer's choice | **Alex** → inbox → **Send text**; then **Elena** | On Elena's status page: **Approve**. | "Elena sees exactly what was found and what it costs, and approves from her phone. The part is already on its way." |
| 7. Walk the lot | **Jordan Lee** | Hold the mic: "U2404 needs wipers and a cabin filter" → "confirm". Then, as Alex, open **Lot** (`G L`). | "One sentence becomes a recon job with its parts checked, and the dispatcher slots it into an idle bay. The recon queue costs this store about ₹3,600 a day, so cars on sale sooner is money." |
| 8. Walk-in | **Alex** | **New walk-in** → "oil change and tire rotation", waiting → **Check bays & parts** → pick **Soonest** or **Least disruption** → **Book**. Or ask by voice: "Walk-in, 2019 Camry, oil change and tire rotation, customer waiting." | "Work, parts and a ready-by time the plan will keep, in seconds. Soonest lets backlog yield; least disruption moves nobody." |
| 9. End of day | Alex → **Impact** (`G I`) | Point at the hero and *Today, at Downtown*. | "Same rules, a hundred simulated days: 95% of promises kept instead of 81%, stalls down by about nine in ten, about ₹2,665 more profit a day for one store. Computed, not assumed." |

## Good moments to add if there's time

- **Language:** ask in Spanish or Hindi, or switch the phone apps with the **EN / ES / HI** button.
- **Policies** (`G O`):
  - Switch the store to **Auto**: the same drafts now run on their own within the rules.
  - Set the dispatcher to **Suggest**: every re-plan becomes a card.
- **Audit** (`G A`): every action has a hash chain. **Tamper test** edits a row, and the chain shows exactly where it broke; **Undo the edit** restores it.
- **⌘K:** type a part number, a VIN tail (the last 8 characters of the VIN) or "white RAV4".
- **A promise at risk:** after the water pump is approved, drag RO 4460 to about 12:30 PM (12:00 to 1:00 works) and approve the plan. The card says it misses the 4:00 PM promise and drafts Elena's options (wait, loaner, reschedule). As Elena, tap **Reschedule**: a confirmation text arrives.
- **A late part:** **Demo moments** → *OEM backorder*, then click the bell. RO 4459 opens with faster sources, and Anil's delay text is drafted in Hindi.
- **End of day:** run or jump the clock to closing. The bell sums up the day and what carries over, and stale re-plan cards clear.
- **Connect another agent** (seat menu): the same tools over MCP for any MCP client.

## If something goes wrong

| Problem | What to do |
|---|---|
| No microphone | Type instead: every voice step has a text box. |
| No network | Leave `GEMINI_API_KEY` empty and restart. The offline engine answers. |
| A card says "the shop changed" | Re-plan. Dispatcher cards refresh themselves on approval. |
| A walk-in says "No room left today" | That's a real answer for a full day. Brakes late in the demo hit it: only Daniel does brakes, and the last pads went to RO 4485. Use the oil change and rotation, or show the brakes walk-in first thing on a fresh day. |
| Anything else | Watch the story. |
