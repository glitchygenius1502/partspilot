import { useEffect, useMemo, useRef, useState } from "react"

import { BAY_TYPE_LABEL, BayTypeIcon } from "@/components/domain/BayTypeIcon"
import { Skeleton } from "@/components/ui/skeleton"
import type { Assignment, Bay, RepairOrder, RiskItem, Technician } from "@/lib/api/types"
import { fmtClock, fmtDuration, fmtHourTick } from "@/lib/time"
import { useLinked } from "@/lib/linked"
import { cn } from "@/lib/utils"

import { JobBlock } from "./JobBlock"
import { DAY_END, DAY_START, pct, placed, type Gap } from "./timeline"

const ROW_H = 46
const LABEL_W = 156
const BAY_ORDER: Record<string, number> = { general: 0, alignment: 1, ev_hv: 2, express: 3 }
const TINTS = ["var(--chart-1)", "var(--chart-2)", "var(--chart-4)", "var(--chart-3)", "var(--ai-4)", "var(--chart-5)"]
/** A steady colour per technician, so the same person reads the same everywhere on the board. */
function techTint(id: string): string {
  let h = 0
  for (const c of id) h = (h * 31 + c.charCodeAt(0)) >>> 0
  return TINTS[h % TINTS.length] ?? TINTS[0]!
}

/**
 * The agent's reasoning, drawn where it matters: when the part is needed, when it can be ready,
 * and the gap between them, on the job's own row. Shown for the RO a person is pointing at or
 * has open, so the board stays calm otherwise. (The same facts are in the radar's text.)
 */
function RiskTrace({ risk }: { risk: RiskItem }) {
  const need = risk.need_by
  if (need == null) return null
  const waiting = risk.parts.filter((p) => p.coverage !== "issued" && p.coverage !== "available")
  const readies = waiting.map((p) => p.earliest_ready).filter((t): t is number => t != null)
  const ready = readies.length ? Math.max(...readies) : null
  const part = waiting.find((p) => p.earliest_ready === ready) ?? waiting[0]
  const spare = ready != null ? need - ready : null
  const ok = spare != null && spare >= 0
  const [from, to] = ready != null ? [Math.min(ready, need), Math.max(ready, need)] : [need, need]
  const tag = "absolute -top-2.5 -translate-x-1/2 rounded-full px-1.5 py-px font-mono text-[0.625rem] leading-4 font-medium whitespace-nowrap shadow-float"
  return (
    <div className="pointer-events-none absolute inset-0 z-[3]" aria-hidden="true">
      {ready != null && (
        <>
          <div
            className={cn("absolute top-1/2 h-0.5 -translate-y-1/2 rounded-full", ok ? "bg-ok/80" : "bg-danger/80")}
            style={{ left: `${pct(from)}%`, width: `${pct(to) - pct(from)}%` }}
          />
          <span
            className={cn("absolute top-1/2 -translate-x-1/2 -translate-y-1/2 rounded-full px-1.5 py-px font-mono text-[0.625rem] leading-4 font-semibold whitespace-nowrap shadow-float", ok ? "bg-ok text-background" : "bg-danger text-background")}
            style={{ left: `${(pct(from) + pct(to)) / 2}%` }}
          >
            {ok ? `${fmtDuration(spare ?? 0)} spare` : `${fmtDuration(-(spare ?? 0))} late`}
          </span>
          <div className="absolute inset-y-0 w-0 border-l-2 border-dashed border-ai-1" style={{ left: `${pct(ready)}%` }}>
            <span className={cn(tag, "bg-ai-1 text-white")}>
              {part?.description ? `${part.description.split(" ").slice(0, 3).join(" ").toLowerCase()} ` : ""}
              {fmtClock(ready).replace(/\s?[AP]M$/, "")}
            </span>
          </div>
        </>
      )}
      <div className={cn("absolute inset-y-0 w-0 border-l-2", ok ? "border-ok" : "border-danger")} style={{ left: `${pct(need)}%` }}>
        <span className={cn(tag, ok ? "bg-surface text-ok ring-1 ring-ok/50" : "bg-surface text-danger ring-1 ring-danger/50")}>
          need {fmtClock(need).replace(/\s?[AP]M$/, "")}
          {ready == null && " · no source yet"}
        </span>
      </div>
    </div>
  )
}

export function BayBoard({
  bays,
  ros,
  risks,
  techs,
  gaps,
  loading,
  clock,
  openTime,
  closeTime,
  selectedId,
  onSelect,
  pxPerHour,
  ghosts = [],
  highlight,
  onMove,
}: {
  ghosts?: Assignment[]
  highlight?: Set<string>
  /** drag-to-reschedule: the user dropped a job on a bay and time */
  onMove?: (roId: string, bayId: string, start: number) => void
  /** null = fit the day to the available width */
  pxPerHour: number | null
  bays: Bay[] | undefined
  ros: RepairOrder[]
  risks: Map<string, RiskItem>
  techs: Map<string, Technician>
  gaps: Gap[]
  loading: boolean
  clock: number
  openTime: number
  closeTime: number
  selectedId: string | null
  onSelect: (id: string) => void
}) {
  const ordered = useMemo(
    () =>
      [...(bays ?? [])].sort(
        (a, b) =>
          (BAY_ORDER[a.type] ?? 9) - (BAY_ORDER[b.type] ?? 9) || a.id.localeCompare(b.id, undefined, { numeric: true })
      ),
    [bays]
  )
  const hours = useMemo(() => {
    const out: number[] = []
    for (let t = Math.ceil(DAY_START / 60) * 60; t <= DAY_END; t += 60) out.push(t)
    return out
  }, [])
  const byBay = useMemo(() => {
    const map = new Map<string, (RepairOrder & { start: number; end: number })[]>()
    for (const ro of ros) if (placed(ro)) map.set(ro.bay_id, [...(map.get(ro.bay_id) ?? []), ro])
    return map
  }, [ros])
  const homeTech = useMemo(() => {
    const map = new Map<string, Technician>()
    for (const t of techs.values()) if (t.home_bay_id) map.set(t.home_bay_id, t)
    return map
  }, [techs])
  const nowVisible = clock >= DAY_START && clock <= DAY_END
  const pointed = useLinked((st) => st.ro)
  const focusId = pointed ?? selectedId
  const focusRisk = focusId ? risks.get(focusId) : undefined
  const focusBay = focusRisk && focusRisk.level !== "green" ? ros.find((r) => r.id === focusId)?.bay_id : undefined
  const ref = useRef<HTMLDivElement>(null)
  const [fitWidth, setFitWidth] = useState(900)
  useEffect(() => {
    const el = ref.current?.parentElement
    if (!el) return
    const ro = new ResizeObserver(([entry]) => entry && setFitWidth(entry.contentRect.width - LABEL_W))
    ro.observe(el)
    return () => ro.disconnect()
  }, [])
  const span = DAY_END - DAY_START
  const timelineWidth = pxPerHour ? (span / 60) * pxPerHour : Math.max(400, fitWidth)
  const pxPerMinute = timelineWidth / span
  const [drag, setDrag] = useState<{ roId: string; dx: number; dy: number } | null>(null)
  const rowIndex = useMemo(() => new Map(ordered.map((b, i) => [b.id, i])), [ordered])

  const target = useMemo(() => {
    if (!drag) return null
    const ro = ros.find((r) => r.id === drag.roId)
    if (!ro || ro.bay_id == null || ro.start == null || ro.end == null) return null
    const from = rowIndex.get(ro.bay_id) ?? 0
    const bay = ordered[Math.max(0, Math.min(ordered.length - 1, from + Math.round(drag.dy / ROW_H)))]
    if (!bay) return null
    const length = ro.end - ro.start
    let start = Math.max(DAY_START, Math.round((ro.start + drag.dx / pxPerMinute) / 5) * 5)
    // Snap to a neighbour's edge when the drop lands within 15 minutes of it.
    for (const other of byBay.get(bay.id) ?? []) {
      if (other.id === ro.id) continue
      if (start < other.end && other.start < start + length) {
        if (other.end - start <= 15) start = other.end
        else if (start + length - other.start <= 15) start = other.start - length
      }
    }
    return { ro, bay, start, end: start + length }
  }, [drag, ros, rowIndex, ordered, pxPerMinute])

  const handleDrag = (roId: string, phase: "move" | "end" | "cancel", dx: number, dy: number) => {
    if (phase === "move") return setDrag({ roId, dx, dy })
    const t = target
    setDrag(null)
    if (phase === "end" && t && onMove && (t.bay.id !== t.ro.bay_id || t.start !== t.ro.start)) onMove(roId, t.bay.id, t.start)
  }

  return (
    <div
      ref={ref}
      className="relative"
      role="grid"
      data-tour="board"
      aria-label="Bay timeline"
      aria-rowcount={ordered.length + 1}
      style={{ width: LABEL_W + timelineWidth }}
    >
      <div className="sticky top-0 z-20 flex h-9 border-b border-border bg-surface/95 backdrop-blur" role="row">
        <div
          role="columnheader"
          style={{ width: LABEL_W }}
          className="sticky left-0 z-10 flex shrink-0 items-center border-r border-border bg-surface px-4 text-2xs font-medium tracking-wide text-fg-3 uppercase"
        >
          Bay
        </div>
        <div role="columnheader" aria-label="Time of day" className="relative flex-1">
          {hours.map((t) => (
            <span
              key={t}
              className={cn(
                "absolute top-1/2 -translate-x-1/2 -translate-y-1/2 font-mono text-2xs text-fg-3 tabular transition-opacity",
                nowVisible && Math.abs(t - clock) < 22 && "opacity-0"
              )}
              style={{ left: `${pct(t)}%` }}
            >
              {fmtHourTick(t)}
            </span>
          ))}
          {nowVisible && (
            <span
              className="absolute top-1/2 z-10 -translate-x-1/2 -translate-y-1/2 rounded-full bg-brand px-1.5 py-px font-mono text-[0.625rem] font-semibold whitespace-nowrap text-primary-foreground tabular shadow-[0_0_14px_-2px_var(--brand)]"
              style={{ left: `${pct(clock)}%` }}
            >
              {fmtClock(clock).replace(/\s?[AP]M$/, "")}
            </span>
          )}
        </div>
      </div>

      <div className="relative">
        <div className="pointer-events-none absolute inset-y-0 right-0" style={{ left: LABEL_W }} aria-hidden="true">
          <div className="absolute inset-y-0 left-0 bg-surface-2/60" style={{ width: `${pct(openTime)}%` }} />
          <div className="absolute inset-y-0 right-0 bg-surface-2/60" style={{ left: `${pct(closeTime)}%` }} />
          {nowVisible && (
            <div
              className="absolute inset-y-0 left-0 bg-[linear-gradient(to_right,transparent,color-mix(in_oklab,var(--background)_35%,transparent))]"
              style={{ width: `${pct(clock)}%` }}
            />
          )}
          {hours.map((t) => (
            <div key={t} className="absolute inset-y-0 w-px bg-border" style={{ left: `${pct(t)}%` }} />
          ))}
        </div>

        {loading &&
          Array.from({ length: 10 }, (_, i) => (
            <div key={i} className="flex border-b border-border" style={{ height: ROW_H }}>
              <div style={{ width: LABEL_W }} className="sticky left-0 z-10 flex shrink-0 items-center gap-2 border-r border-border bg-surface px-4">
                <Skeleton className="size-4" />
                <Skeleton className="h-3 w-20" />
              </div>
              <div className="relative flex-1">
                <Skeleton className="absolute top-2 bottom-2" style={{ left: `${10 + i * 5}%`, width: "14%" }} />
              </div>
            </div>
          ))}

        {ordered.map((bay, i) => {
          const owner = homeTech.get(bay.id)
          return (
            <div key={bay.id} role="row" aria-rowindex={i + 2} className="group flex border-b border-border" style={{ height: ROW_H }}>
              <div
                role="rowheader"
                style={{ width: LABEL_W }}
                className="sticky left-0 z-10 flex shrink-0 items-center gap-2.5 border-r border-border bg-surface px-4"
                title={`${bay.name} · ${BAY_TYPE_LABEL[bay.type]} · ${bay.equipment.join(", ")}`}
              >
                <BayTypeIcon type={bay.type} className={cn("text-fg-3", bay.type === "ev_hv" && "text-info")} />
                <div className="min-w-0 flex-1 leading-tight">
                  <div className="truncate text-sm font-medium text-foreground">{bay.name}</div>
                  <div className="truncate text-2xs text-fg-3">{owner ? owner.name.split(" ")[0] : BAY_TYPE_LABEL[bay.type]}</div>
                </div>
                {owner && (
                  <span
                    aria-hidden="true"
                    className="grid size-6 shrink-0 place-items-center rounded-full font-mono text-[0.5625rem] font-semibold"
                    style={{ background: `color-mix(in oklab, ${techTint(owner.id)} 20%, var(--surface))`, color: `color-mix(in oklab, ${techTint(owner.id)} 55%, var(--foreground))` }}
                  >
                    {owner.name.split(" ").map((w) => w[0]).join("").slice(0, 2)}
                  </span>
                )}
              </div>
              <div role="gridcell" aria-label={`${bay.name} schedule`} className="relative flex-1 transition-colors group-hover:bg-surface-2/30">
                {gaps
                  .filter((g) => g.bayId === bay.id)
                  .map((g) => (
                    <div
                      data-gap
                      key={`${g.start}`}
                      className="absolute top-1.5 bottom-1.5 flex items-center justify-center overflow-hidden rounded-md border border-dashed border-fg-4/35 bg-[repeating-linear-gradient(135deg,transparent_0_5px,color-mix(in_oklab,var(--fg-4)_13%,transparent)_5px_7px)]"
                      style={{ left: `${pct(g.start)}%`, width: `${pct(g.end) - pct(g.start)}%` }}
                      role="img"
                      aria-label={`Idle ${fmtDuration(g.end - g.start)}`}
                    >
                      {(g.end - g.start) * pxPerMinute >= 64 && (
                        <span className="rounded-xs bg-surface/90 px-1 text-[0.625rem] font-medium whitespace-nowrap text-fg-3">
                          Idle {fmtDuration(g.end - g.start)}
                        </span>
                      )}
                    </div>
                  ))}
                {ghosts
                  .filter((g) => g.bay_id === bay.id)
                  .map((g) => (
                    <div
                      key={`ghost-${g.ro_id}`}
                      aria-hidden="true"
                      className="absolute top-1 bottom-1 rounded-md border border-dashed border-fg-4/70 bg-transparent"
                      style={{ left: `${pct(g.start)}%`, width: `${pct(g.end) - pct(g.start)}%` }}
                    />
                  ))}
                {target && target.bay.id === bay.id && (
                  <div
                    aria-hidden="true"
                    className="pointer-events-none absolute top-0.5 bottom-0.5 z-20 flex items-end justify-start rounded-md border-2 border-dashed border-brand bg-brand-soft"
                    style={{ left: `${pct(target.start)}%`, width: `${pct(target.end) - pct(target.start)}%` }}
                  >
                    <span className="absolute -top-6 left-0 rounded-sm bg-foreground px-1.5 py-0.5 font-mono text-2xs whitespace-nowrap text-background">
                      {target.bay.name} · {fmtClock(target.start)}
                    </span>
                  </div>
                )}
                {focusRisk && focusBay === bay.id && <RiskTrace risk={focusRisk} />}
                {(byBay.get(bay.id) ?? []).map((ro) => (
                  <JobBlock
                    key={ro.id}
                    ro={ro}
                    risk={risks.get(ro.id)}
                    tech={ro.tech_id ? techs.get(ro.tech_id) : undefined}
                    selected={selectedId === ro.id}
                    onSelect={onSelect}
                    pxWidth={(ro.end - ro.start) * pxPerMinute}
                    clock={clock}
                    highlighted={highlight?.has(ro.id)}
                    draggable={!!onMove && (ro.status === "scheduled" || ro.status === "checked_in")}
                    drag={drag?.roId === ro.id ? drag : null}
                    onDrag={handleDrag}
                  />
                ))}
              </div>
            </div>
          )
        })}

        {nowVisible && (
          <div className="pointer-events-none absolute inset-y-0 right-0 z-[1]" style={{ left: LABEL_W }} aria-hidden="true">
            <div className="absolute inset-y-0 w-px bg-brand shadow-[0_0_10px_1px_color-mix(in_oklab,var(--brand)_70%,transparent)]" style={{ left: `${pct(clock)}%` }} />
          </div>
        )}
      </div>
    </div>
  )
}
