import { CalendarCheckIcon, CheckIcon, MagnifyingGlassIcon, ShieldCheckIcon, TruckIcon, WarningIcon } from "@phosphor-icons/react"
import type { ReactNode } from "react"

import { AiMark } from "@/components/brand/AiMark"
import { cn } from "@/lib/utils"

import { Reveal, SectionHead } from "./Reveal"

/* Small, faithful pieces of the real screens: each step shows what a person actually sees. */

function Frame({ children, className }: { children: ReactNode; className?: string }) {
  return <div className={cn("relative h-48 overflow-hidden rounded-xl border border-border bg-background/70 p-3", className)}>{children}</div>
}

function CatchSnippet() {
  return (
    <Frame>
      <div className="relative rounded-lg border border-border bg-surface p-3">
        <span className="absolute inset-y-2 left-0 w-0.5 rounded-full bg-warn" aria-hidden="true" />
        <div className="flex items-center gap-2 pl-2">
          <WarningIcon weight="fill" className="size-4 text-warn" />
          <span className="truncate text-[0.8125rem] font-medium">Brake pads short</span>
          <span className="ml-auto font-mono text-2xs text-warn tabular">3h 20m</span>
        </div>
        <p className="mt-1 truncate pl-6 font-mono text-2xs text-fg-3">RO 4485 · 2020 Camry · 11:00</p>
        <p className="mt-1.5 pl-6 text-xs leading-snug text-fg-2">The last set went to RO 4452 at 7:40 AM.</p>
        <div className="mt-2 flex items-center gap-2 pl-6 text-2xs whitespace-nowrap text-fg-3">
          <span className="rounded-xs border border-border px-1">At booking</span>
          <span className="ml-auto font-mono">₹2,340 at stake</span>
        </div>
      </div>
    </Frame>
  )
}

function SourceSnippet() {
  const rows = [
    { name: "Northgate", kind: "Sister store", ready: "10:05", cost: "₹3,248", w: "92%", best: true },
    { name: "Metro Auto Parts", kind: "Aftermarket", ready: "10:00", cost: "₹2,339", w: "64%" },
    { name: "Toyota PDC", kind: "OEM", ready: "Tomorrow", cost: "₹3,248", w: "28%" },
  ]
  return (
    <Frame className="space-y-1.5">
      {rows.map((r) => (
        <div key={r.name} className={cn("rounded-lg border bg-surface px-2.5 py-1.5", r.best ? "border-brand/50" : "border-border")}>
          <div className="flex items-center gap-2 text-xs whitespace-nowrap">
            <span className="truncate font-medium text-foreground">{r.name}</span>
            {r.best ? <span className="ml-auto rounded-xs bg-brand-soft px-1 text-2xs font-medium text-brand-ink">Best</span> : <span className="ml-auto text-2xs text-fg-3">{r.kind}</span>}
          </div>
          <div className="mt-1.5 flex items-center gap-2">
            <span className="h-1 flex-1 overflow-hidden rounded-full bg-surface-3">
              <span className={cn("block h-full rounded-full", r.best ? "bg-brand" : "bg-fg-4/60")} style={{ width: r.w }} />
            </span>
            <span className="shrink-0 text-right font-mono text-2xs text-fg-3 tabular">
              {r.ready} · {r.cost}
            </span>
          </div>
        </div>
      ))}
    </Frame>
  )
}

function PlanSnippet() {
  // Three bays; the outlined job is the one the plan moved, the dashed box where it was.
  return (
    <Frame>
      <div className="space-y-2 pt-1">
        {[
          [{ l: 4, w: 46, t: "4460" }, { l: 54, w: 36, t: "4466" }],
          [{ l: 10, w: 40, t: "4485 · brakes", moved: true }, { l: 54, w: 34, t: "Recon", fill: true }],
          [{ l: 2, w: 30, t: "4452" }, { l: 36, w: 30, t: "Walk-in", fill: true }],
        ].map((row, i) => (
          <div key={i} className="relative h-8 rounded-md bg-surface/60">
            {i === 1 && <span className="absolute top-1 bottom-1 rounded-md border border-dashed border-fg-4/60" style={{ left: "54%", width: "18%" }} aria-hidden="true" />}
            {row.map((b) => (
              <span
                key={b.t}
                className={cn(
                  "absolute top-1 bottom-1 flex items-center truncate rounded-md border px-1.5 font-mono text-[0.625rem]",
                  "moved" in b && b.moved ? "ring-ai text-foreground" : "fill" in b && b.fill ? "border-brand/60 bg-brand-soft text-foreground" : "border-border-strong bg-surface-3 text-fg-2"
                )}
                style={{ left: `${b.l}%`, width: `${b.w}%` }}
              >
                {b.t}
              </span>
            ))}
          </div>
        ))}
      </div>
      <div className="mt-3 grid grid-cols-2 gap-2 font-mono text-2xs whitespace-nowrap text-fg-3 tabular">
        <span className="rounded-md bg-surface/60 px-2 py-1">
          idle <span className="text-ok">−5h 10m</span>
        </span>
        <span className="rounded-md bg-surface/60 px-2 py-1">
          at stake <span className="text-fg-4 line-through">₹2,760</span> <span className="text-ok">₹0</span>
        </span>
      </div>
    </Frame>
  )
}

function ActSnippet() {
  return (
    <Frame>
      <div className="rounded-lg border border-warn/40 bg-surface p-3">
        <div className="flex items-center gap-1.5 text-2xs font-medium tracking-wide text-fg-3 uppercase">
          <TruckIcon className="size-3.5" /> Transfer · RO 4485
        </div>
        <p className="mt-1 text-[0.8125rem] leading-snug font-medium">1 × brake pad set from Northgate</p>
        <p className="mt-1 flex items-center gap-1 text-2xs text-fg-3">
          <ShieldCheckIcon className="size-3" /> Assist mode: drafted for your approval
        </p>
        <div className="mt-2.5 flex items-center gap-2">
          <span className="inline-flex items-center gap-1 rounded-md bg-brand px-2 py-1 text-xs font-medium text-primary-foreground">
            <CheckIcon weight="bold" className="size-3" /> Approve
          </span>
          <span className="px-1.5 text-xs text-fg-2">Reject</span>
          <span className="ml-auto truncate font-mono text-2xs text-fg-4">#97c3c2</span>
        </div>
      </div>
    </Frame>
  )
}

const STEPS = [
  {
    icon: MagnifyingGlassIcon,
    title: "Catch it at booking",
    body: "Every appointment and write-up is checked against the shelf, reservations and deliveries, plus the work a tech is likely to find. The shortage shows up hours before the car is on a lift.",
    tags: ["Availability at need time", "Phantom stock", "Learned add-ons"],
    snippet: <CatchSnippet />,
  },
  {
    icon: TruckIcon,
    title: "Find it across the group",
    body: "Shelf, orders, sister stores, network partners, vendors, the OEM. Each option is ranked by what it does to the day, not by price alone, and store agents negotiate with each other.",
    tags: ["Agent-to-agent", "Equivalents", "Cost of delay"],
    snippet: <SourceSnippet />,
  },
  {
    icon: CalendarCheckIcon,
    title: "Re-plan the shop",
    body: "A constraint solver re-sequences bays and technicians around the part's arrival: the job keeps its promise, ready work fills the gap, and as few people as possible are moved.",
    tags: ["OR-Tools CP-SAT", "Minimal churn", "What-if"],
    snippet: <PlanSnippet />,
  },
  {
    icon: ShieldCheckIcon,
    title: "Act, with you in charge",
    body: "Transfers, orders, texts and plans follow each store's policy: advise, assist, or auto within guardrails. Every action is explained, written to a tamper-evident log, and undoable.",
    tags: ["Policy tiers", "Audit chain", "Undo"],
    snippet: <ActSnippet />,
  },
]

export function LoopSection() {
  return (
    <section id="how" className="relative border-b border-border">
      <div className="mx-auto max-w-7xl px-5 py-24">
        <SectionHead
          eyebrow="How it works"
          title={
            <>
              Detect, source, re-plan, act. <span className="text-fg-3">All day, on its own.</span>
            </>
          }
          lede="One loop, running on the events Tekion ARC already produces. Here is what each step looks like on screen."
        />
        <div className="relative mt-14">
          {/* the loop's thread, with a light running along it */}
          <div aria-hidden="true" className="absolute top-[22px] right-[6%] left-[6%] hidden h-px overflow-hidden bg-gradient-to-r from-transparent via-border-strong to-transparent lg:block">
            <span className="absolute -top-px h-[3px] w-24 rounded-full bg-gradient-to-r from-transparent via-brand to-transparent motion-safe:[animation:flow-x_5s_linear_infinite]" />
          </div>
          <ol className="grid gap-5 md:grid-cols-2 lg:grid-cols-4">
            {STEPS.map((step, i) => (
              <Reveal as="li" key={step.title} delay={i * 0.08} className="flex flex-col">
                <div className="relative z-10 mb-5 flex items-center gap-3">
                  <span className="ring-ai flex size-11 items-center justify-center rounded-xl bg-surface">
                    <step.icon className="size-5 text-foreground" />
                  </span>
                  <span className="font-mono text-xs text-fg-3 tabular">0{i + 1}</span>
                </div>
                <div className="flex flex-1 flex-col rounded-2xl border border-border bg-surface/80 p-4 transition-colors hover:border-border-strong">
                  {step.snippet}
                  <h3 className="mt-5 flex items-center gap-2 text-lg font-semibold tracking-tight">
                    {step.title}
                    {i === 3 && <AiMark className="size-4" />}
                  </h3>
                  <p className="mt-2 flex-1 text-sm leading-relaxed text-fg-2">{step.body}</p>
                  <ul className="mt-4 flex flex-wrap gap-1.5">
                    {step.tags.map((t) => (
                      <li key={t} className="rounded-full border border-border px-2 py-0.5 text-2xs text-fg-3">
                        {t}
                      </li>
                    ))}
                  </ul>
                </div>
              </Reveal>
            ))}
          </ol>
        </div>
      </div>
    </section>
  )
}
