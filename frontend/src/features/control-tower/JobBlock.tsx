import { LockSimpleIcon, WarningIcon } from "@phosphor-icons/react"
import { motion } from "motion/react"
import { useRef } from "react"

import { StatusDot } from "@/components/common/StatusDot"
import { Badge } from "@/components/ui/badge"
import { HoverCard, HoverCardContent, HoverCardTrigger } from "@/components/ui/hover-card"
import type { RepairOrder, RiskItem, Technician } from "@/lib/api/types"
import { fmtClock } from "@/lib/time"
import { linkProps, useLinked } from "@/lib/linked"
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
  clock,
  highlighted = false,
  draggable = false,
  drag,
  onDrag,
}: {
  pxWidth: number
  /** shop time: an in-progress job fills up to it */
  clock?: number
  highlighted?: boolean
  draggable?: boolean
  /** current pointer offset while this block is being dragged */
  drag?: { dx: number; dy: number } | null
  onDrag?: (roId: string, phase: "move" | "end" | "cancel", dx: number, dy: number) => void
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
  const linked = useLinked((s) => s.ro === ro.id)
  const progress =
    ro.status === "in_progress" && clock != null && ro.end > ro.start ? Math.max(0, Math.min(1, (clock - ro.start) / (ro.end - ro.start))) : null
  const origin = useRef<{ x: number; y: number; moved: boolean } | null>(null)
  const justDragged = useRef(false)

  const pointer = {
    onPointerDown: (e: React.PointerEvent<HTMLButtonElement>) => {
      if (!draggable || e.button !== 0) return
      origin.current = { x: e.clientX, y: e.clientY, moved: false }
      e.currentTarget.setPointerCapture(e.pointerId)
    },
    onPointerMove: (e: React.PointerEvent<HTMLButtonElement>) => {
      const o = origin.current
      if (!o) return
      const dx = e.clientX - o.x
      const dy = e.clientY - o.y
      if (!o.moved && Math.hypot(dx, dy) < 5) return
      o.moved = true
      onDrag?.(ro.id, "move", dx, dy)
    },
    onPointerUp: (e: React.PointerEvent<HTMLButtonElement>) => {
      const o = origin.current
      origin.current = null
      if (o?.moved) {
        justDragged.current = true
        onDrag?.(ro.id, "end", e.clientX - o.x, e.clientY - o.y)
      }
    },
    onPointerCancel: () => {
      if (origin.current?.moved) onDrag?.(ro.id, "cancel", 0, 0)
      origin.current = null
    },
  }

  return (
    <HoverCard openDelay={350} closeDelay={80} open={drag ? false : undefined}>
      <HoverCardTrigger asChild>
        <motion.button
          layout="position"
          layoutId={`job-${ro.id}`}
          transition={{ type: "spring", stiffness: 420, damping: 38 }}
          type="button"
          {...pointer}
          {...linkProps(ro.id)}
          aria-label={`RO ${ro.number}, ${ro.vehicle_label}, ${STATUS_LABEL[ro.status]}${flagged ? `, ${risk.headline}` : ""}`}
          aria-pressed={selected}
          onClick={() => {
            if (justDragged.current) {
              justDragged.current = false
              return
            }
            onSelect(ro.id)
          }}
          className={cn(
            "absolute top-1 bottom-1 z-[2] flex min-w-0 flex-col justify-center overflow-hidden rounded-md border text-left shadow-[inset_0_1px_0_color-mix(in_oklab,white_7%,transparent)] transition-[border-color,background-color,box-shadow] duration-150",
            "focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none",
            STATUS_STYLE[ro.status] ?? STATUS_STYLE.scheduled,
            flagged && ro.status !== "waiting_on_parts" && (risk.level === "red" ? "border-danger/70" : "border-warn/70"),
            selected && "ring-2 ring-brand ring-offset-1 ring-offset-surface",
            highlighted && !selected && "ring-ai shadow-[0_0_0_1px_transparent]",
            linked && !selected && "z-20 border-brand shadow-[0_0_0_3px_color-mix(in_oklab,var(--brand)_28%,transparent),0_0_18px_color-mix(in_oklab,var(--brand)_35%,transparent)]",
            draggable && "cursor-grab active:cursor-grabbing",
            drag && "z-30 opacity-90 shadow-float",
            tiny ? "px-0" : "px-2"
          )}
          style={{
            left: `${pct(ro.start)}%`,
            width: `${width}%`,
            x: drag?.dx ?? 0,
            y: drag?.dy ?? 0,
            touchAction: draggable ? "none" : undefined,
          }}
        >
          {progress != null && (
            // how far the job has got: fills up as the shop clock moves
            <span
              aria-hidden="true"
              className="pointer-events-none absolute inset-y-0 left-0 border-r border-brand/80 bg-[linear-gradient(90deg,color-mix(in_oklab,var(--brand)_6%,transparent),color-mix(in_oklab,var(--brand)_30%,transparent))] transition-[width] duration-700"
              style={{ width: `${progress * 100}%` }}
            />
          )}
          <span className="relative flex items-center gap-1.5 leading-none">
            {ro.pinned && <LockSimpleIcon weight="fill" className="size-3 shrink-0 text-danger" aria-label="Pinned to lift" />}
            {!tiny && <span className="font-mono text-[0.6875rem] font-semibold whitespace-nowrap tabular">{ro.number}</span>}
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
          {!compact && <span className="relative mt-1 truncate text-[0.6875rem] leading-none text-fg-3">{ro.vehicle_label}</span>}
        </motion.button>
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
