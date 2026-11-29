import {
  ArrowRightIcon,
  BrainIcon,
  CalendarCheckIcon,
  ChatsCircleIcon,
  DeviceMobileIcon,
  FingerprintIcon,
  HeadsetIcon,
  MagnifyingGlassIcon,
  PackageIcon,
  PlugsConnectedIcon,
  ShieldCheckIcon,
  SquaresFourIcon,
  TruckIcon,
  WrenchIcon,
  PlayCircleIcon,
} from "@phosphor-icons/react"
import { useQuery } from "@tanstack/react-query"
import { Link } from "react-router"

import { requestStory } from "@/lib/story"

import { AiMark } from "@/components/brand/AiMark"
import { Wordmark } from "@/components/brand/Logo"
import { Button } from "@/components/ui/button"
import { api } from "@/lib/api/client"
import type { S } from "@/lib/api/types"

import { HeroBoard } from "./HeroBoard"

type Summary = S["PublicSummary"]

const money = (v: number) => `$${Math.round(v).toLocaleString("en-US")}`
const pct = (v: number) => `${Math.round(v * 100)}%`
/** One decimal, rounded half up (2.15 → "2.2"; toFixed would give float's "2.1"). */
const one = (v: number) => (Math.round(v * 10 + 1e-9) / 10).toFixed(1)
const thousands = (v: number) => `$${Math.round(v / 1000)}k`

function useSummary() {
  return useQuery({ queryKey: ["public-summary"], queryFn: () => api.get<Summary>("/api/public/summary"), staleTime: 300_000 })
}

function Stat({ value, label, note }: { value: string; label: string; note?: string }) {
  return (
    <div className="border-t border-border pt-4">
      <div className="font-mono text-3xl font-semibold tracking-tight text-foreground tabular sm:text-4xl">{value}</div>
      <div className="mt-1 text-sm font-medium text-foreground">{label}</div>
      {note && <div className="mt-0.5 text-xs text-fg-3">{note}</div>}
    </div>
  )
}

const STEPS = [
  {
    icon: MagnifyingGlassIcon,
    title: "Catch it at booking",
    body: "Every appointment and write-up is checked against shelf, reservations and inbound deliveries, plus the work a tech is likely to find. The shortage surfaces hours before the car is on a lift.",
    tags: ["ATP by need time", "Phantom stock", "Learned add-ons"],
  },
  {
    icon: TruckIcon,
    title: "Find it across the group",
    body: "Own shelf, what's already on order, sister stores, network partners, local vendors, the OEM. Each option is ranked by what it does to the schedule, not by price alone. Store agents negotiate with each other.",
    tags: ["Agent-to-agent", "Equivalents", "Cost of delay"],
  },
  {
    icon: CalendarCheckIcon,
    title: "Re-plan the shop",
    body: "A constraint solver re-sequences bays and technicians around the part's arrival: the stalled car keeps its lift, ready work fills the gap, promise times are protected, and churn stays low.",
    tags: ["OR-Tools CP-SAT", "Minimal churn", "What-if"],
  },
  {
    icon: ShieldCheckIcon,
    title: "Act, with you in charge",
    body: "Transfers, orders, customer texts and plans go through each store's policy: advise, assist, or auto within guardrails. Every action is explained, signed into a tamper-evident log, and undoable.",
    tags: ["Policy tiers", "Audit chain", "Undo"],
  },
]

const SEATS = [
  { icon: SquaresFourIcon, title: "Service manager", body: "Control Tower: bays, risks, the inbox and one-click re-plans." },
  { icon: PackageIcon, title: "Parts manager", body: "Transfer requests from sister stores, counts, and what to stock." },
  { icon: HeadsetIcon, title: "Service advisor", body: "Customer texts drafted in their language, with honest ETAs." },
  { icon: WrenchIcon, title: "Technician", body: "A phone app: my jobs, scan to confirm the pick, report hands-free." },
  { icon: DeviceMobileIcon, title: "Customer", body: "A status link that answers back: approve work, take a loaner." },
]

/** The front door for judges: the story in one scroll, real numbers, and a way into the live demo. */
export function LandingPage() {
  const { data: s } = useSummary()
  return (
    <div className="min-h-dvh bg-background text-foreground">
      <header className="sticky top-0 z-30 border-b border-border bg-background/85 backdrop-blur">
        <div className="mx-auto flex h-14 max-w-6xl items-center gap-6 px-5">
          <Wordmark className="text-base" />
          <nav className="hidden items-center gap-5 text-sm text-fg-2 md:flex" aria-label="Sections">
            <a href="#how" className="hover:text-foreground">How it works</a>
            <a href="#results" className="hover:text-foreground">Results</a>
            <a href="#agent" className="hover:text-foreground">The agent</a>
            <a href="#architecture" className="hover:text-foreground">Architecture</a>
          </nav>
          <Button asChild size="sm" className="ml-auto">
            <Link to="/start">
              Launch the live demo <ArrowRightIcon />
            </Link>
          </Button>
        </div>
      </header>

      <main>
        <section className="relative overflow-hidden border-b border-border">
          <div className="hairline-grid pointer-events-none absolute inset-0 [background-size:56px_56px] opacity-50 [mask-image:radial-gradient(ellipse_at_20%_10%,black,transparent_65%)]" />
          <div className="relative mx-auto grid max-w-6xl items-center gap-12 px-5 py-16 lg:grid-cols-[minmax(0,5fr)_minmax(0,6fr)] lg:py-24">
            <div>
              <p className="mb-5 inline-flex items-center gap-2 rounded-full border border-border bg-surface px-3 py-1 text-xs text-fg-2">
                <AiMark className="size-3.5" /> Service Parts Shortage Resolver · built on Tekion ARC
              </p>
              <h1 className="text-[2.6rem] leading-[1.04] font-semibold tracking-[-0.03em] sm:text-[3.4rem]">Keep every bay earning.</h1>
              <p className="mt-5 max-w-xl text-lg leading-relaxed text-fg-2">
                PartsPilot catches the missing part before the car is on the lift, finds it across the dealer group, and re-plans the
                shop so no bay sits idle. People approve; it does the legwork.
              </p>
              <div className="mt-8 flex flex-wrap items-center gap-3">
                <Button asChild size="lg" className="h-11 px-5 text-base">
                  <Link to="/start">
                    Launch the live demo <ArrowRightIcon />
                  </Link>
                </Button>
                <Button size="lg" variant="outline" className="ring-ai h-11 gap-2 text-base" onClick={requestStory}>
                  <PlayCircleIcon weight="fill" /> Watch the story · 3 min
                </Button>
              </div>
              <p className="mt-4 text-xs text-fg-3">No sign-up. Each visit gets its own private, simulated dealership day.</p>
            </div>
            <HeroBoard />
          </div>
        </section>

        <section className="border-b border-border bg-surface">
          <div className="mx-auto grid max-w-6xl gap-8 px-5 py-14 md:grid-cols-3">
            <div className="md:col-span-1">
              <h2 className="text-sm font-medium tracking-wide text-fg-3 uppercase">The problem</h2>
              <p className="mt-3 text-xl leading-snug font-semibold tracking-tight">
                Most shortages are found when a technician reaches for the part. By then the car is on the lift and the bay is earning nothing.
              </p>
            </div>
            <div className="grid gap-6 sm:grid-cols-3 md:col-span-2">
              <Stat value={s ? one(s.stalls_per_day.before) : "—"} label="jobs stalled a day" note="at one busy store, before PartsPilot" />
              <Stat value={s ? `${Math.round(s.minutes_to_source.before)} min` : "—"} label="to find a source" note="median, once someone notices" />
              <Stat value={s ? pct(1 - s.promises_kept.before) : "—"} label="of promise times missed" note="customers waiting at the counter" />
            </div>
          </div>
        </section>

        <section id="how" className="border-b border-border">
          <div className="mx-auto max-w-6xl px-5 py-16">
            <h2 className="text-3xl font-semibold tracking-tight">Detect, source, re-plan, act.</h2>
            <p className="mt-2 max-w-2xl text-fg-2">One loop, running all day on the events Tekion ARC already produces.</p>
            <ol className="mt-10 grid gap-px overflow-hidden rounded-xl border border-border bg-border md:grid-cols-2 lg:grid-cols-4">
              {STEPS.map((step, i) => (
                <li key={step.title} className="flex flex-col bg-surface p-6">
                  <div className="flex items-center gap-2 text-fg-3">
                    <step.icon className="size-5" />
                    <span className="font-mono text-xs tabular">0{i + 1}</span>
                  </div>
                  <h3 className="mt-4 text-base font-semibold">{step.title}</h3>
                  <p className="mt-2 flex-1 text-sm leading-relaxed text-fg-2">{step.body}</p>
                  <ul className="mt-4 flex flex-wrap gap-1.5">
                    {step.tags.map((t) => (
                      <li key={t} className="rounded-sm border border-border px-1.5 py-0.5 text-2xs text-fg-3">
                        {t}
                      </li>
                    ))}
                  </ul>
                </li>
              ))}
            </ol>
          </div>
        </section>

        <section id="results" className="border-b border-border bg-surface">
          <div className="mx-auto max-w-6xl px-5 py-16">
            <div className="flex flex-wrap items-end justify-between gap-4">
              <div>
                <h2 className="text-3xl font-semibold tracking-tight">Measured, not promised.</h2>
                <p className="mt-2 max-w-2xl text-fg-2">
                  {s ? `${s.days} simulated days` : "100 simulated days"}, each played twice on identical appointments, stock, walk-ins and
                  surprises: once the way dealers work today, once with PartsPilot.
                </p>
              </div>
              {s && (
                <p className="font-mono text-sm text-fg-2 tabular">
                  PartsPilot came out ahead on {s.days_won} of {s.days} days
                </p>
              )}
            </div>
            <div className="mt-10 grid gap-8 sm:grid-cols-2 lg:grid-cols-3">
              <Stat
                value={s ? `+${money(s.gp_per_day.mean)}` : "—"}
                label="labor gross profit a day, per store"
                note={s ? `95% CI ${money(s.gp_per_day.lo)}–${money(s.gp_per_day.hi)} · about ${thousands(s.gp_per_year.mean)} a year` : undefined}
              />
              <Stat value={s ? `${pct(s.promises_kept.before)} → ${pct(s.promises_kept.after)}` : "—"} label="promise times kept" />
              <Stat value={s ? `${one(s.stalls_per_day.before)} → ${one(s.stalls_per_day.after)}` : "—"} label="jobs stalled a day" />
              <Stat value={s ? `${Math.round(s.minutes_to_source.before)} → ${one(s.minutes_to_source.after)} min` : "—"} label="to choose a source" />
              <Stat value={s ? pct(s.caught_early) : "—"} label="of shortages caught before the lift" note="at booking or write-up" />
              <Stat
                value={s ? `${one(s.idle_hours_per_day.before - s.idle_hours_per_day.after)} h` : "—"}
                label="fewer idle technician hours a day"
              />
            </div>
            <p className="mt-8 max-w-3xl text-xs leading-relaxed text-fg-3">
              Synthetic dealership (three stores plus two network partners, Austin, TX). Labor at $182/h with 70% gross margin. The
              baseline orders parts when the job stalls and calls sister stores by phone; the comparison is paired by day. Reproduce it
              with <code className="font-mono">python -m app.sim.montecarlo --days 100</code>.
            </p>
          </div>
        </section>

        <section className="border-b border-border">
          <div className="mx-auto max-w-6xl px-5 py-16">
            <h2 className="text-3xl font-semibold tracking-tight">Everyone in the shop gets a seat.</h2>
            <p className="mt-2 max-w-2xl text-fg-2">Same simulated day, five points of view. Switch between them at any time in the demo.</p>
            <ul className="mt-10 grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
              {SEATS.map((seat) => (
                <li key={seat.title} className="rounded-xl border border-border bg-surface p-5">
                  <seat.icon className="size-5 text-fg-3" />
                  <h3 className="mt-3 text-sm font-semibold">{seat.title}</h3>
                  <p className="mt-1 text-sm leading-relaxed text-fg-2">{seat.body}</p>
                </li>
              ))}
            </ul>
          </div>
        </section>

        <section id="agent" className="border-b border-border bg-surface">
          <div className="mx-auto grid max-w-6xl gap-10 px-5 py-16 lg:grid-cols-2">
            <div>
              <p className="inline-flex items-center gap-2 text-sm text-fg-3">
                <AiMark className="size-4" /> Ask PartsPilot
              </p>
              <h2 className="mt-2 text-3xl font-semibold tracking-tight">An agent that does the legwork and never signs for you.</h2>
              <p className="mt-3 text-fg-2">
                Type or talk, in English, Spanish or Hindi. PartsPilot reads the shop through its tools, explains why a job is at risk, and
                prepares the transfer, the order, the text or the plan. Then it waits for a person.
              </p>
            </div>
            <ul className="grid gap-4 sm:grid-cols-2">
              {[
                { icon: ChatsCircleIcon, t: s ? `${pct(s.agent_tool_accuracy)} tool accuracy` : "Tool accuracy", b: s ? `${s.agent_cases} test questions in ${s.agent_languages} languages pick the right tool and arguments.` : "" },
                { icon: HeadsetIcon, t: "Voice, about 1 s to answer", b: "Gemini Live through our server. Talk over it to interrupt; say “confirm” after a read-back." },
                { icon: FingerprintIcon, t: "Nothing runs on a model's say-so", b: "Spoken confirms are checked against your own words, the read-back and your role." },
                { icon: ShieldCheckIcon, t: "Customer names stay home", b: "Tools hand the model IDs and facts; names, phones and texts never leave the server." },
                { icon: BrainIcon, t: s ? `Learns: ${pct(1 - s.addon_brier.after / Math.max(1e-6, s.addon_brier.before))} better guesses` : "Learns from history", b: "Add-on rates learned from the store's own jobs beat the rules of thumb on held-out days." },
                { icon: PlugsConnectedIcon, t: "Open to other agents (MCP)", b: "The same tools, the same guardrails, for any agent platform that speaks MCP." },
              ].map((f) => (
                <li key={f.t} className="rounded-lg border border-border bg-background p-4">
                  <f.icon className="size-5 text-fg-3" />
                  <div className="mt-2 text-sm font-semibold">{f.t}</div>
                  <p className="mt-1 text-sm leading-relaxed text-fg-2">{f.b}</p>
                </li>
              ))}
            </ul>
          </div>
        </section>

        <section id="architecture" className="border-b border-border">
          <div className="mx-auto max-w-6xl px-5 py-16">
            <h2 className="text-3xl font-semibold tracking-tight">How it's built.</h2>
            <p className="mt-2 max-w-2xl text-fg-2">Engines do the math; the model talks and orchestrates. Every number on screen comes from an engine.</p>
            <div className="mt-10 grid gap-3 text-sm lg:grid-cols-[1fr_auto_2fr_auto_1fr] lg:items-stretch">
              <div className="rounded-xl border border-border bg-surface p-5">
                <div className="text-2xs font-medium tracking-wide text-fg-3 uppercase">In</div>
                <ul className="mt-2 space-y-1.5 text-fg-2">
                  <li>Tekion ARC events: bookings, write-ups, findings, receipts</li>
                  <li>Store stock, reservations and inbound</li>
                  <li>Sister stores and network partners</li>
                </ul>
              </div>
              <ArrowRightIcon className="mx-auto hidden size-5 self-center text-fg-4 lg:block" />
              <div className="grid gap-3 sm:grid-cols-2">
                {[
                  ["Detector", "Availability at need time, P80 delivery risk, phantom stock"],
                  ["Sourcing", "Six tiers, equivalents, agent-to-agent negotiation"],
                  ["Optimizer", "CP-SAT re-sequencing with churn and promise costs"],
                  ["Policy + audit", "Tiers, guardrails, SHA-256 chained log, undo"],
                ].map(([t, b]) => (
                  <div key={t} className="rounded-xl border border-border bg-surface p-4">
                    <div className="font-semibold">{t}</div>
                    <div className="mt-1 text-fg-2">{b}</div>
                  </div>
                ))}
                <div className="ring-ai rounded-xl p-4 sm:col-span-2">
                  <div className="flex items-center gap-2 font-semibold">
                    <AiMark className="size-4" /> Agent layer
                  </div>
                  <div className="mt-1 text-fg-2">Gemini tool loop and Gemini Live voice over the engines' tools; offline fallback; MCP server</div>
                </div>
              </div>
              <ArrowRightIcon className="mx-auto hidden size-5 self-center text-fg-4 lg:block" />
              <div className="rounded-xl border border-border bg-surface p-5">
                <div className="text-2xs font-medium tracking-wide text-fg-3 uppercase">Out</div>
                <ul className="mt-2 space-y-1.5 text-fg-2">
                  <li>Transfers, orders, texts and plans, approved per policy</li>
                  <li>A live board, inbox and audit trail</li>
                  <li>Phones for techs and customers</li>
                </ul>
              </div>
            </div>
            <p className="mt-6 text-xs text-fg-3">FastAPI · OR-Tools CP-SAT · Google Gemini · React, TypeScript, Tailwind · synthetic data only</p>
          </div>
        </section>

        <section className="bg-surface">
          <div className="mx-auto flex max-w-6xl flex-col items-start gap-6 px-5 py-16 md:flex-row md:items-center md:justify-between">
            <div>
              <h2 className="text-2xl font-semibold tracking-tight">See a whole day in ten minutes.</h2>
              <p className="mt-1 text-fg-2">Pick a seat, play the morning, throw in a curveball, and watch the shop re-plan.</p>
            </div>
            <Button asChild size="lg" className="h-11 px-5 text-base">
              <Link to="/start">
                Launch the live demo <ArrowRightIcon />
              </Link>
            </Button>
          </div>
        </section>
      </main>

      <footer className="border-t border-border">
        <div className="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-3 px-5 py-6 text-xs text-fg-3">
          <span>PartsPilot · Team Twix (Lekhni Bakliwal, Mehak Verma · IIIT Kota) · Tek-Qubit Women of Impact 2026</span>
          <span>A hackathon prototype on synthetic data, not a Tekion product.</span>
        </div>
      </footer>
    </div>
  )
}
