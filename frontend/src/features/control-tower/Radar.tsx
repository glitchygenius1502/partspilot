import { CheckCircleIcon, TimerIcon, WarningIcon, WarningOctagonIcon } from "@phosphor-icons/react"
import { AnimatePresence, motion } from "motion/react"

import { Skeleton } from "@/components/ui/skeleton"
import type { RepairOrder, RiskItem } from "@/lib/api/types"
import { fmtClock, fmtDuration, usd } from "@/lib/time"
import { linkProps, useLinked } from "@/lib/linked"
import { cn } from "@/lib/utils"

import { CHECKPOINT_LABEL } from "./labels"

function RadarItem({
  risk,
  ro,
  selected,
  onSelect,
}: {
  risk: RiskItem
  ro: RepairOrder | undefined
  selected: boolean
  onSelect: (id: string) => void
}) {
  const red = risk.level === "red"
  const Icon = red ? WarningOctagonIcon : WarningIcon
  const evidence = risk.reasons.filter((r) => r.code !== "RUNWAY").slice(0, 2)
  const runway = risk.lead_minutes
  const linked = useLinked((s) => s.ro === risk.ro_id)
  return (
    <motion.li
      layout
      initial={{ opacity: 0, y: -6 }}
      animate={{ opacity: 1, y: 0 }}
      exit={{ opacity: 0, height: 0 }}
      transition={{ duration: 0.22, ease: [0.2, 0.8, 0.2, 1] }}
    >
      <button
        type="button"
        onClick={() => onSelect(risk.ro_id)}
        {...linkProps(risk.ro_id)}
        aria-pressed={selected}
        className={cn(
          "group relative w-full border-b border-border px-4 py-3 text-left transition-colors hover:bg-surface-2/60",
          "focus-visible:bg-surface-2 focus-visible:outline-none",
          (selected || linked) && "bg-surface-2"
        )}
      >
        <span className={cn("absolute inset-y-2 left-0 w-1 rounded-r-full", red ? "bg-danger shadow-[0_0_12px_var(--danger)]" : "bg-warn shadow-[0_0_12px_var(--warn)]")} />
        <div className="flex items-start gap-2.5">
          <Icon weight="fill" className={cn("mt-0.5 size-4 shrink-0", red ? "text-danger" : "text-warn")} />
          <div className="min-w-0 flex-1">
            <div className="flex items-baseline justify-between gap-2">
              <span className="line-clamp-2 text-sm leading-snug font-semibold text-foreground">{risk.headline}</span>
              {runway != null && !risk.stalled && runway > 0 && (
                <span
                  className={cn("flex shrink-0 items-center gap-1 rounded-full px-1.5 py-px font-mono text-2xs font-medium tabular", red ? "bg-danger-soft text-danger" : "bg-warn-soft text-warn")}
                  title="Time left before the bay is committed"
                >
                  <TimerIcon weight="bold" className="size-3" aria-hidden="true" />
                  {fmtDuration(runway)}
                </span>
              )}
            </div>
            <div className="mt-0.5 truncate text-xs text-fg-3">
              <span className="font-mono text-fg-2">RO {risk.ro_number}</span>
              {ro && ` · ${ro.vehicle_label} · ${ro.customer_label}`}
              {ro?.start != null && ` · ${fmtClock(ro.start)}`}
            </div>
            <ul className="mt-1.5 space-y-0.5">
              {evidence.map((r) => (
                <li key={r.code + r.text} className="line-clamp-2 text-xs leading-snug text-fg-2">
                  {r.text}
                </li>
              ))}
            </ul>
            <div className="mt-2 flex items-center gap-2 text-2xs whitespace-nowrap text-fg-3">
              <span className="rounded-xs border border-border px-1 py-px">{CHECKPOINT_LABEL[risk.checkpoint]}</span>
              <span className="font-mono tabular">{fmtClock(risk.detected_at)}</span>
              {risk.cost_of_delay > 0 && (
                <span className="ml-auto font-mono tabular text-fg-2">{usd.format(risk.cost_of_delay)} at stake</span>
              )}
            </div>
          </div>
        </div>
      </button>
    </motion.li>
  )
}

export function Radar({
  risks,
  ros,
  loading,
  selectedId,
  onSelect,
}: {
  risks: RiskItem[]
  ros: Map<string, RepairOrder>
  loading: boolean
  selectedId: string | null
  onSelect: (id: string) => void
}) {
  const red = risks.filter((r) => r.level === "red").length
  const amber = risks.length - red
  return (
    <section data-tour="radar" aria-label="Shortage radar" className="flex min-h-0 flex-col border-r border-border bg-surface">
      <header className="flex h-9 shrink-0 items-center justify-between border-b border-border px-4">
        <span className="flex items-center gap-1.5 text-2xs font-medium tracking-wide whitespace-nowrap text-fg-3 uppercase">
          <span className="relative flex size-1.5" aria-hidden="true">
            {risks.length > 0 && <span className="absolute inline-flex size-full rounded-full bg-warn opacity-70 motion-safe:animate-ping" />}
            <span className={cn("relative inline-flex size-1.5 rounded-full", risks.length ? "bg-warn" : "bg-ok")} />
          </span>
          Shortage radar
        </span>
        <span className="flex items-center gap-1.5 font-mono text-2xs whitespace-nowrap tabular">
          {red > 0 && <span className="rounded-full bg-danger-soft px-1.5 py-px text-danger">{red} critical</span>}
          {amber > 0 && <span className="rounded-full bg-warn-soft px-1.5 py-px text-warn">{amber} at risk</span>}
          {red + amber === 0 && <span className="text-ok">all clear</span>}
        </span>
      </header>
      <ul className="min-h-0 flex-1 overflow-auto" aria-live="polite">
        {loading &&
          Array.from({ length: 3 }, (_, i) => (
            <li key={i} className="space-y-2 border-b border-border px-4 py-3">
              <Skeleton className="h-3.5 w-2/3" />
              <Skeleton className="h-3 w-1/2" />
              <Skeleton className="h-3 w-5/6" />
            </li>
          ))}
        <AnimatePresence initial={false}>
          {risks.map((r) => (
            <RadarItem key={r.ro_id} risk={r} ro={ros.get(r.ro_id)} selected={selectedId === r.ro_id} onSelect={onSelect} />
          ))}
        </AnimatePresence>
        {!loading && risks.length === 0 && (
          <li className="flex flex-col items-center px-6 py-12 text-center">
            <CheckCircleIcon weight="fill" className="size-6 text-ok" />
            <div className="mt-2 text-sm font-medium text-foreground">All clear</div>
            <p className="mt-1 text-xs text-fg-3">Every open RO has its parts covered at the time it needs them.</p>
          </li>
        )}
      </ul>
    </section>
  )
}
