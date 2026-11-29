/** One short tour per seat: what each part of its home screen is for, in the order you'd use it. */
import type { Role } from "@/lib/api/types"

export interface TourStep {
  target: string // CSS selector, usually [data-tour=...]
  title: string
  body: string
}

export interface TourDef {
  id: Role
  home: string // the path this tour belongs to
  intro: string
  steps: TourStep[]
}

const t = (id: string) => `[data-tour="${id}"]`

const OFFICE: TourStep[] = [
  {
    target: t("radar"),
    title: "Shortage radar",
    body: "Every job, checked against the shelf before it reaches a bay. Worst first, with the reason and the dollars at stake if nothing changes.",
  },
  {
    target: t("board"),
    title: "The day, live",
    body: "Who's on what, in which bay, and where a job is waiting on a part. Drag a job to move it and PartsPilot re-plans around you.",
  },
  {
    target: t("inbox"),
    title: "Your inbox",
    body: "Transfers, orders, texts and re-plans PartsPilot drafted for you. Each one says which rule decided it, and one click approves.",
  },
  {
    target: t("replan"),
    title: "Re-plan the day",
    body: "The optimizer re-plans bays, technicians and parts sources together, and shows every change before you apply it.",
  },
  {
    target: t("walkin"),
    title: "Walk-ins",
    body: "Quote a walk-in in seconds: the work, whether the parts are here, and a ready-by time the plan will keep.",
  },
  {
    target: t("agents"),
    title: "Five agents, your rules",
    body: "Parts, dispatcher, comms, counts and the store agents. See what each one did and why, and undo it.",
  },
  {
    target: t("clock"),
    title: "A simulated day",
    body: "It's 7:45 at Summit Auto Downtown. Play the day, speed it up, or throw in a curveball from Demo moments.",
  },
  {
    target: t("ask"),
    title: "Ask PartsPilot",
    body: "Ask anything, or hold Space and talk, in English, Spanish or Hindi. It never acts without your confirm.",
  },
]

export const TOURS: TourDef[] = [
  { id: "service_manager", home: "/app/control-tower", intro: "A one-minute tour of the Control Tower.", steps: OFFICE },
  { id: "advisor", home: "/app/control-tower", intro: "A one-minute tour of the Control Tower.", steps: OFFICE },
  {
    id: "parts_manager",
    home: "/app/parts-desk",
    intro: "A one-minute tour of the Parts Desk.",
    steps: [
      {
        target: t("requests"),
        title: "Requests from other stores",
        body: "When a sister store asks for a part, Northgate's agent checks your own promises first, then agrees, counters or declines. You sign off on anything unusual.",
      },
      {
        target: t("counts"),
        title: "Shelf counts",
        body: "PartsPilot doesn't trust a bin it hasn't seen counted lately when a job depends on it. Count it, and the plan adjusts.",
      },
      {
        target: t("search"),
        title: "Find anything",
        body: "Any part, RO, person or car on the lot. ⌘K from anywhere.",
      },
      { target: t("agents"), title: "Your agents", body: "What each agent did under your policy, with undo." },
      { target: t("ask"), title: "Ask PartsPilot", body: "Where can we get it? What's at risk? Ask, or hold Space and talk." },
    ],
  },
  {
    id: "technician",
    home: "/tech",
    intro: "A 30-second tour of your phone.",
    steps: [
      { target: t("tech-job"), title: "Your next job", body: "What's next, where its parts are, and what's still missing. Start and finish from here." },
      { target: t("tech-scan"), title: "Scan to confirm", body: "Scan each part at the pick. A wrong part is caught before it's on the car." },
      { target: t("tech-report"), title: "Report it hands-free", body: "Found something? Say it. PartsPilot finds the work and the parts, and asks the customer for you." },
    ],
  },
  {
    id: "lot_associate",
    home: "/lot",
    intro: "A 30-second tour of the lot walk.",
    steps: [
      { target: t("lot-log"), title: "Log a car", body: "Hold the button and say it: “U2404 needs wipers and a cabin filter.” Say confirm, and it becomes a recon job." },
      { target: t("lot-find"), title: "Find any car", body: "Stock number, the last digits of the VIN, or “white RAV4”." },
      { target: t("lot-map"), title: "The lot", body: "Every spot, tinted by stage. A yellow dot means nobody has seen that car in a week." },
    ],
  },
  {
    id: "customer",
    home: "/status",
    intro: "What your status page shows.",
    steps: [
      { target: t("status-card"), title: "Where your car is", body: "Each step of the visit, and an honest ready-by time." },
      { target: t("status-messages"), title: "Messages", body: "If we find something, you'll see what it is and what it costs, and answer right here." },
    ],
  },
]

export function tourFor(role: Role | undefined, path: string): TourDef | undefined {
  return TOURS.find((x) => x.id === role && path.startsWith(x.home))
}
