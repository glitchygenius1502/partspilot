/**
 * Story mode: the whole product in one day, played by the real app.
 *
 * Every step drives the real API and screens (switch seat, raise the day's events, press the same
 * buttons a person would), and agent turns use the offline engine, so the story plays the same way
 * every time. Captions are also the narration script: `npm run story:voice` (backend) records each
 * one with the agent's own voice into public/story/<id>.m4a. Keep the words generic; the live
 * numbers are on screen.
 */

export interface StoryCtx {
  seat: (personaId: string) => Promise<void>
  nav: (path: string) => Promise<void>
  waitFor: (selector: string, ms?: number) => Promise<Element>
  waitText: (scope: string, text: string, ms?: number) => Promise<HTMLElement>
  clickText: (scope: string, text: string, ms?: number) => Promise<void>
  fill: (selector: string, value: string) => Promise<void>
  post: <T = unknown>(path: string, body?: unknown) => Promise<T>
  until: (check: () => Promise<boolean> | boolean, ms?: number) => Promise<void>
  actions: () => Promise<{ proposed_by: string; status: string }[]>
  clickFirst: (scope: string) => Promise<void>
  ask: (text: string, view: "tech" | "lot") => Promise<void>
  openAgents: (open: boolean) => void
  sleep: (ms: number) => Promise<void>
}

export interface StoryStep {
  id: string // narration clip: public/story/<id>.m4a
  chapter: number
  caption: string
  target?: string // what the spotlight follows while the caption plays
  before?: (c: StoryCtx) => Promise<void>
  after?: (c: StoryCtx) => Promise<void>
}

export const CHAPTERS = [
  "Morning",
  "Caught at booking",
  "Store to store",
  "The day changes",
  "Found on the lift",
  "The customer's choice",
  "Walk the lot",
  "Walk-in",
  "End of day",
]

const tour = (id: string) => `[data-tour="${id}"]`
const SHEET = '[data-slot="sheet-content"]'

export const STEPS: StoryStep[] = [
  {
    id: "s01",
    chapter: 0,
    target: tour("radar"),
    caption:
      "It's seven forty-five at Summit Auto Downtown. Forty-four repair orders, twelve bays, eight technicians. PartsPilot has already checked every job against the shelf.",
    before: async (c) => {
      await c.waitFor(tour("radar"))
    },
  },
  {
    id: "s02",
    chapter: 0,
    target: tour("board"),
    caption: "This is the day as it stands. Every job knows its bay, its technician, and whether its parts are really there.",
  },
  {
    id: "s03",
    chapter: 1,
    target: tour("radar"),
    caption:
      "An online booking arrives: front brakes on a Camry. The last set of pads is already promised to another job. PartsPilot catches it at booking, hours before a bay is committed.",
    before: async (c) => {
      await c.post("/api/scenario/script/book-brakes")
      await c.waitText(tour("radar"), "4485")
    },
  },
  {
    id: "s04",
    chapter: 1,
    target: tour("inbox"),
    caption: "It found pads at Northgate, a sister store sixteen kilometres away, and drafted the transfer. In Assist mode, a person approves.",
    before: async (c) => {
      await c.waitText(tour("inbox"), "Approve request")
    },
  },
  {
    id: "s05",
    chapter: 1,
    target: tour("inbox"),
    caption: "One click, and the request goes to Northgate.",
    before: async (c) => {
      await c.clickText(tour("inbox"), "Approve request")
    },
  },
  {
    id: "s06",
    chapter: 2,
    target: tour("requests"),
    caption:
      "At Northgate, the store's own agent checks its promises first. It can spare one set, but the value is over the parts manager's limit, so Nora signs off.",
    before: async (c) => {
      await c.seat("pm-northgate")
      await c.waitText(tour("requests"), "Approve and send")
    },
  },
  {
    id: "s07",
    chapter: 2,
    target: tour("requests"),
    caption: "Approved. A driver is booked, and Downtown's plan updates by itself.",
    before: async (c) => {
      await c.clickText(tour("requests"), "Approve and send")
    },
  },
  {
    id: "s08",
    chapter: 3,
    target: tour("board"),
    caption:
      "A customer won't make it in. The dispatcher agent re-plans the day on its own, inside the store's guardrails. No customer notices, and idle bays fill with backlog work.",
    before: async (c) => {
      await c.seat("sm-downtown")
      await c.waitFor(tour("board"))
      await c.post("/api/sim/disruptions", { kind: "no_show" })
      await c.until(async () => {
        const acts = await c.actions()
        return acts.some((a) => a.proposed_by === "Dispatcher agent")
      }, 45_000) // a slow machine may need the dispatcher's longer second solve
    },
  },
  {
    id: "s09",
    chapter: 3,
    target: '[aria-labelledby="agent-dispatcher"]',
    caption: "Every move is explained and audited, and one click undoes it.",
    before: async (c) => {
      c.openAgents(true)
      await c.waitFor('[aria-labelledby="agent-dispatcher"]')
    },
    after: async (c) => {
      c.openAgents(false)
      await c.sleep(400)
    },
  },
  {
    id: "s10",
    chapter: 4,
    target: SHEET,
    caption: "Maria finds a leaking water pump on Elena's RAV4. She just says it, and PartsPilot matches the work and the parts.",
    before: async (c) => {
      await c.seat("tech-maria")
      await c.waitFor(tour("tech-report"))
      await c.clickText(tour("tech-job"), "Report")
      await c.waitFor(SHEET)
      await c.ask("RO 4460: the water pump is leaking", "tech")
      await c.waitText(SHEET, "Add to RO 4460")
    },
  },
  {
    id: "s11",
    chapter: 4,
    target: SHEET,
    caption: "Confirmed. Before anything is ordered, PartsPilot drafts a text asking Elena, in her own language.",
    before: async (c) => {
      await c.clickText(SHEET, "Add to RO 4460")
    },
  },
  {
    id: "s12",
    chapter: 5,
    target: tour("inbox"),
    caption: "Alex reviews the text, and sends it.",
    before: async (c) => {
      await c.seat("sm-downtown")
      await c.waitText(tour("inbox"), "Send text")
    },
    after: async (c) => {
      await c.clickText(tour("inbox"), "Send text")
    },
  },
  {
    id: "s13",
    chapter: 5,
    target: tour("status-messages"),
    caption: "Elena sees exactly what was found and what it costs, and approves it from her phone. The part is already on its way.",
    before: async (c) => {
      await c.seat("cust-elena")
      await c.waitFor(tour("status-messages"))
    },
    after: async (c) => {
      await c.clickFirst('[role="group"]') // the first answer is "yes, go ahead"
    },
  },
  {
    id: "s14",
    chapter: 6,
    target: tour("lot-log"),
    caption: "Jordan walks the used lot. One sentence turns into a reconditioning job, with its parts checked.",
    before: async (c) => {
      await c.seat("lot-jordan")
      await c.waitFor(tour("lot-log"))
      await c.ask("U2404 needs wipers and a cabin filter", "lot")
      await c.waitText(tour("lot-log"), "Log U2404")
    },
  },
  {
    id: "s15",
    chapter: 6,
    target: tour("lot-log"),
    caption: "Logged. The dispatcher puts it in an idle bay, so the car is for sale sooner. Every day in recon costs the store money.",
    before: async (c) => {
      await c.clickText(tour("lot-log"), "Log U2404")
    },
  },
  {
    id: "s16",
    chapter: 7,
    target: SHEET,
    caption: "A walk-in at the service drive. In seconds: the work, whether the parts are here, and a ready-by time the plan will keep.",
    before: async (c) => {
      await c.seat("sm-downtown")
      await c.nav("/app/control-tower?walkin=1")
      await c.fill("#wi-concern", "Oil change and tire rotation")
      await c.clickText(SHEET, "Check bays")
      await c.waitFor('[role="radiogroup"][aria-label="Choose a slot"]', 20_000)
    },
  },
  {
    id: "s17",
    chapter: 7,
    target: tour("board"),
    caption: "Booked. The same engine checks its parts and keeps its promise.",
    before: async (c) => {
      await c.clickText(SHEET, "Book for")
      await c.sleep(800)
    },
  },
  {
    id: "s18",
    chapter: 8,
    target: tour("impact-hero"),
    caption:
      "Across a hundred simulated days, the same rules keep ninety-five percent of promises instead of eighty-one, cut stalls by about nine in ten, and add about two thousand six hundred rupees of profit a day for one store.",
    before: async (c) => {
      await c.nav("/app/impact")
      await c.waitFor(tour("impact-hero"), 20_000)
    },
  },
  {
    id: "s19",
    chapter: 8,
    caption:
      "That's PartsPilot: the parts shortage resolver inside Tekion ARC, with the dispatcher and the lot walk on the same engine. The day is yours to explore.",
  },
]
