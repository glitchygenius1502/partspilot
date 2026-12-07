import {
  ArrowDownIcon,
  ArrowRightIcon,
  ArrowUpIcon,
  ArrowsLeftRightIcon,
  CheckIcon,
  PlusIcon,
  PlayIcon,
  ProhibitIcon,
  TruckIcon,
  XIcon,
  type Icon,
} from "@phosphor-icons/react"
import { motion } from "motion/react"
import { useEffect, useState } from "react"

import { AiMark } from "@/components/brand/AiMark"
import { Button } from "@/components/ui/button"
import type { Plan, PlanChange, PlanMetrics } from "@/lib/api/types"
import { fmtDuration, inr } from "@/lib/time"
import { cn } from "@/lib/utils"

const KIND: Record<string, { icon: Icon; label: string }> = {
  pulled_forward: { icon: ArrowUpIcon, label: "Pulled forward" },
  pushed_later: { icon: ArrowDownIcon, label: "Pushed later" },
  reassigned: { icon: ArrowsLeftRightIcon, label: "Reassigned" },
  scheduled: { icon: PlusIcon, label: "Fills a gap" },
  resumed: { icon: PlayIcon, label: "Resumes" },
  unscheduled: { icon: ProhibitIcon, label: "Off today" },
  source: { icon: TruckIcon, label: "Sourcing" },
}

function Metric({
  label,
  before,
  after,
  format,
  better,
}: {
  label: string
  before: number
  after: number
  format: (n: number) => string
  better: "lower" | "higher"
}) {
  const improved = better === "lower" ? after < before : after > before
  const worse = better === "lower" ? after > before : after < before
  return (
    <div className="rounded-md border border-border bg-surface px-3 py-2">
      <div className="text-2xs text-fg-3">{label}</div>
      {format(before) === format(after) ? (
        <div className="mt-1 flex items-baseline gap-1.5 font-mono text-sm tabular">
          <span className="font-medium text-foreground">{format(after)}</span>
          <span className="font-sans text-2xs text-fg-3">no change</span>
        </div>
      ) : (
        <div className="mt-1 flex items-baseline gap-1.5 font-mono text-sm tabular">
          <span className="text-fg-3 line-through decoration-fg-4">{format(before)}</span>
          <ArrowRightIcon className="size-3 text-fg-4" />
          <span className={cn("font-medium", improved ? "text-ok" : worse ? "text-warn" : "text-foreground")}>{format(after)}</span>
        </div>
      )}
    </div>
  )
}

function Metrics({ before, after }: { before: PlanMetrics; after: PlanMetrics }) {
  return (
    <div className="grid grid-cols-2 gap-2">
      <Metric label="Idle tech time ahead" before={before.idle_tech_minutes} after={after.idle_tech_minutes} format={fmtDuration} better="lower" />
      <Metric label="Parts risks" before={before.stalls} after={after.stalls} format={String} better="lower" />
      <Metric label="Promises missed" before={before.late_jobs} after={after.late_jobs} format={String} better="lower" />
      <Metric label="GP at stake" before={before.at_stake} after={after.at_stake} format={(n) => inr.format(n)} better="lower" />
    </div>
  )
}

function ChangeRow({ c, onFocus }: { c: PlanChange; onFocus: (roId: string) => void }) {
  const k = KIND[c.kind] ?? KIND.reassigned!
  return (
    <li>
      <button
        type="button"
        onClick={() => onFocus(c.ro_id)}
        className="flex w-full items-start gap-2.5 rounded-md px-2 py-1.5 text-left hover:bg-surface-2 focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none"
      >
        <span
          className={cn(
            "mt-0.5 grid size-5 shrink-0 place-items-center rounded-sm",
            c.kind === "pushed_later" || c.kind === "unscheduled" ? "bg-warn-soft text-warn" : c.kind === "source" ? "bg-info-soft text-info" : "bg-brand-soft text-brand-ink"
          )}
          title={k.label}
        >
          <k.icon className="size-3" weight="bold" />
        </span>
        <span className="text-xs leading-snug text-fg-2">{c.note}</span>
      </button>
    </li>
  )
}

const STEPS = ["Reading the shop", "Checking parts and sources", "Searching technician, bay and time options", "Proving the best plan"]

export function Planning({ jobs }: { jobs: number }) {
  const [i, setI] = useState(0)
  useEffect(() => {
    const t = window.setInterval(() => setI((v) => Math.min(STEPS.length - 1, v + 1)), 750)
    return () => window.clearInterval(t)
  }, [])
  return (
    <div className="flex flex-1 flex-col items-center justify-center gap-4 p-8 text-center" role="status" aria-live="polite">
      <div className="bg-ai relative grid size-12 place-items-center rounded-full">
        <div className="absolute inset-[3px] rounded-full bg-surface" />
        <AiMark className="relative size-6" active />
      </div>
      <div>
        <div className="text-sm font-medium text-foreground">Re-planning the day</div>
        <div className="mt-1 text-xs text-fg-3">{jobs} open jobs · techs, bays, promise times and every part source together</div>
      </div>
      <ol className="space-y-1 text-left text-xs">
        {STEPS.map((s, n) => (
          <li key={s} className={cn("flex items-center gap-2", n < i ? "text-fg-3" : n === i ? "text-foreground" : "text-fg-4")}>
            {n < i ? <CheckIcon className="size-3 text-ok" /> : <span className={cn("size-1.5 rounded-full", n === i ? "animate-pulse-soft bg-brand" : "bg-fg-4")} />}
            {s}
          </li>
        ))}
      </ol>
    </div>
  )
}

export function PlanPanel({
  plan,
  applying,
  onApprove,
  onDiscard,
  onFocus,
  pinNote,
}: {
  plan: Plan
  applying: boolean
  onApprove: () => void
  onDiscard: () => void
  onFocus: (roId: string) => void
  pinNote?: string | null
}) {
  const schedule = plan.diff.filter((c) => c.kind !== "source")
  const sourcing = plan.diff.filter((c) => c.kind === "source")
  const nothing = plan.diff.length === 0
  return (
    <motion.div className="flex min-h-0 flex-1 flex-col" initial={{ opacity: 0, x: 12 }} animate={{ opacity: 1, x: 0 }}>
      <header className="border-b border-border px-5 pt-4 pb-4">
        <div className="flex items-center gap-2">
          <AiMark className="size-4" />
          <h2 className="text-sm font-semibold text-foreground">Proposed plan</h2>
          <span className="ml-auto font-mono text-2xs text-fg-3 tabular">
            {plan.solver === "greedy" ? "Quick fallback" : plan.solve_status === "optimal" ? "Best possible plan" : "Best found in time"} · {(plan.solve_ms / 1000).toFixed(1)} s
          </span>
          <Button variant="ghost" size="icon-sm" onClick={onDiscard} aria-label="Discard plan">
            <XIcon />
          </Button>
        </div>
        <p className="mt-2 text-sm leading-snug text-fg-2">{plan.headline}</p>
        {pinNote && <p className="mt-2 rounded-sm bg-surface-2 px-2.5 py-1.5 text-xs text-fg-2">{pinNote}</p>}
      </header>
      <div className="min-h-0 flex-1 space-y-5 overflow-auto px-5 py-4">
        <Metrics before={plan.before} after={plan.after} />
        {schedule.length > 0 && (
          <section>
            <h3 className="mb-1.5 text-2xs font-medium tracking-wide text-fg-3 uppercase">Schedule · {schedule.length} changes</h3>
            <ul className="-mx-2 space-y-0.5">
              {schedule.map((c, i) => (
                <ChangeRow key={c.ro_id + c.kind + i} c={c} onFocus={onFocus} />
              ))}
            </ul>
          </section>
        )}
        {sourcing.length > 0 && (
          <section>
            <h3 className="mb-1.5 text-2xs font-medium tracking-wide text-fg-3 uppercase">Parts</h3>
            <ul className="-mx-2 space-y-0.5">
              {sourcing.map((c, i) => (
                <ChangeRow key={c.ro_id + i} c={c} onFocus={onFocus} />
              ))}
            </ul>
          </section>
        )}
        {plan.notes.length > 0 && <p className="text-2xs text-fg-4">{plan.notes.join(" · ")}</p>}
      </div>
      <footer className="flex items-center gap-2 border-t border-border px-5 py-3">
        <Button onClick={onApprove} disabled={applying || nothing} className="flex-1">
          <CheckIcon /> {nothing ? "Nothing to change" : applying ? "Applying…" : "Approve plan"}
        </Button>
        <Button variant="outline" onClick={onDiscard} disabled={applying}>
          Discard
        </Button>
      </footer>
    </motion.div>
  )
}
