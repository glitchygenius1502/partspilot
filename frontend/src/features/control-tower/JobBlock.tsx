import { LockSimpleIcon, WarningIcon } from "@phosphor-icons/react"

import { StatusDot } from "@/components/common/StatusDot"
import { Badge } from "@/components/ui/badge"
import { HoverCard, HoverCardContent, HoverCardTrigger } from "@/components/ui/hover-card"
import type { RepairOrder, RiskItem, Technician } from "@/lib/api/types"
import { fmtClock } from "@/lib/time"
import { cn, initials } from "@/lib/utils"

import { pct } from "./timeline"
import { PAY_LABEL, RISK_LABEL, STATUS_LABEL, STATUS_TONE } from "./labels"

const STATUS_STYLE: Record<string, string> = {
  scheduled: "border-border-strong bg-surface-3/70 text-foreground hover:bg-surface-3",
  checked_in: "border-border-strong bg-surface-3/70 text-foreground hover:bg-surface-3",
  in_progress: "border-brand/45 bg-brand-soft text-foreground hover:border-brand/70",
  waiting_on_parts:
    "border-danger/60 text-foreground bg-[repeating-linear-gradient(135deg,var(--danger-soft)_0_6px,transparent_6px_12px)] bg-danger-soft/40",
  done: "border-border bg-surface-2 text-fg-3 hover:text-fg-2",
}

export function JobBlock({
  ro,
  risk,
  tech,
  selected,
  onSelect,
  pxWidth,
}: {
  pxWidth: number
  ro: RepairOrder & { start: number; end: number }
  risk: RiskItem | undefined
  tech: Technician | undefined
  selected: boolean
  onSelect: (id: string) => void
}) {
  const width = pct(ro.end) - pct(ro.start)
  const tiny = pxWidth < 34 // too narrow for text: color and hover only
  const compact = pxWidth < 84
  const flagged = risk && risk.level !== "green"
  const summary = ro.lines.map((l) => l.description).join(" · ")

  return (
    <HoverCard openDelay={350} closeDelay={80}>
      <HoverCardTrigger asChild>
        <button
          type="button"
          role="gridcell"
          aria-label={`RO ${ro.number}, ${ro.vehicle_label}, ${STATUS_LABEL[ro.status]}${flagged ? `, ${risk.headline}` : ""}`}
          aria-pressed={selected}
          onClick={() => onSelect(ro.id)}
          className={cn(
            "absolute top-1 bottom-1 flex min-w-0 flex-col justify-center overflow-hidden rounded-md border text-left transition-[border-color,background-color,box-shadow] duration-150",
            "focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none",
            STATUS_STYLE[ro.status] ?? STATUS_STYLE.scheduled,
            flagged && ro.status !== "waiting_on_parts" && (risk.level === "red" ? "border-danger/70" : "border-warn/70"),
            selected && "ring-2 ring-brand ring-offset-1 ring-offset-surface",
            tiny ? "px-0" : "px-2"
          )}
          style={{ left: `${pct(ro.start)}%`, width: `${width}%` }}
        >
          <span className="flex items-center gap-1.5 leading-none">
            {ro.pinned && <LockSimpleIcon weight="fill" className="size-3 shrink-0 text-danger" aria-label="Pinned to lift" />}
            {!tiny && <span className="font-mono text-[0.6875rem] font-semibold tabular">{ro.number}</span>}
            {!compact && tech && (
              <span className="rounded-xs bg-background/60 px-1 font-mono text-[0.625rem] text-fg-3">
                {initials(tech.name)}
              </span>
            )}
            {flagged && !tiny && (
              <WarningIcon
                weight="fill"
                className={cn("ml-auto size-3 shrink-0", risk.level === "red" ? "text-danger" : "text-warn")}
              />
            )}
          </span>
          {!compact && <span className="mt-1 truncate text-[0.6875rem] leading-none text-fg-3">{ro.vehicle_label}</span>}
        </button>
      </HoverCardTrigger>
      <HoverCardContent side="top" align="start" className="w-72 p-0">
        <div className="border-b border-border px-3 py-2.5">
          <div className="flex items-center gap-2">
            <span className="font-mono text-sm font-semibold">RO {ro.number}</span>
            <span className="flex items-center gap-1.5 text-xs text-fg-3">
              <StatusDot tone={STATUS_TONE[ro.status]} /> {STATUS_LABEL[ro.status]}
            </span>
          </div>
          <div className="mt-0.5 text-sm text-fg-2">
            {ro.vehicle_label} · {ro.customer_label}
          </div>
        </div>
        <div className="space-y-1.5 px-3 py-2.5 text-xs">
          <div className="text-fg-2">{summary}</div>
          <div className="flex justify-between font-mono text-fg-3 tabular">
            <span>
              {fmtClock(ro.start)}–{fmtClock(ro.end)}
            </span>
            <span>{tech?.name ?? "Unassigned"}</span>
          </div>
          <div className="flex flex-wrap gap-1 pt-0.5">
            <Badge variant="outline">{ro.waiter ? "Waiter" : "Drop-off"}</Badge>
            <Badge variant="outline">{PAY_LABEL[ro.pay_type]}</Badge>
            <Badge variant="outline">Promise {fmtClock(ro.promise_time)}</Badge>
          </div>
          {flagged && (
            <div className={cn("mt-1 rounded-sm px-2 py-1.5", risk.level === "red" ? "bg-danger-soft" : "bg-warn-soft")}>
              <div className={cn("font-medium", risk.level === "red" ? "text-danger" : "text-warn")}>
                {RISK_LABEL[risk.level]} · {risk.headline}
              </div>
            </div>
          )}
        </div>
      </HoverCardContent>
    </HoverCard>
  )
}
