import { useEffect, useMemo, useRef, useState } from "react"

import { BAY_TYPE_LABEL, BayTypeIcon } from "@/components/domain/BayTypeIcon"
import { Skeleton } from "@/components/ui/skeleton"
import type { Bay, RepairOrder, RiskItem, Technician } from "@/lib/api/types"
import { fmtDuration, fmtHourTick } from "@/lib/time"
import { cn } from "@/lib/utils"

import { JobBlock } from "./JobBlock"
import { DAY_END, DAY_START, pct, placed, type Gap } from "./timeline"

const ROW_H = 46
const LABEL_W = 156
const BAY_ORDER: Record<string, number> = { general: 0, alignment: 1, ev_hv: 2, express: 3 }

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
}: {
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

  return (
    <div
      ref={ref}
      className="relative"
      role="grid"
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
              className="absolute top-1/2 -translate-x-1/2 -translate-y-1/2 font-mono text-2xs text-fg-3 tabular"
              style={{ left: `${pct(t)}%` }}
            >
              {fmtHourTick(t)}
            </span>
          ))}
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
                <div className="min-w-0 leading-tight">
                  <div className="truncate text-sm font-medium text-foreground">{bay.name}</div>
                  <div className="truncate text-2xs text-fg-3">{owner ? owner.name.split(" ")[0] : BAY_TYPE_LABEL[bay.type]}</div>
                </div>
              </div>
              <div className="relative flex-1 transition-colors group-hover:bg-surface-2/30">
                {gaps
                  .filter((g) => g.bayId === bay.id)
                  .map((g) => (
                    <div
                      data-gap
                      key={`${g.start}`}
                      className="absolute top-1.5 bottom-1.5 flex items-center justify-center overflow-hidden rounded-md border border-dashed border-danger/45 bg-[repeating-linear-gradient(135deg,transparent_0_5px,var(--danger-soft)_5px_7px)]"
                      style={{ left: `${pct(g.start)}%`, width: `${pct(g.end) - pct(g.start)}%` }}
                      aria-label={`Idle ${fmtDuration(g.end - g.start)}`}
                    >
                      {(g.end - g.start) * pxPerMinute >= 64 && (
                        <span className="rounded-xs bg-surface/90 px-1 text-[0.625rem] font-medium whitespace-nowrap text-danger">
                          Idle {fmtDuration(g.end - g.start)}
                        </span>
                      )}
                    </div>
                  ))}
                {(byBay.get(bay.id) ?? []).map((ro) => (
                  <JobBlock
                    key={ro.id}
                    ro={ro}
                    risk={risks.get(ro.id)}
                    tech={ro.tech_id ? techs.get(ro.tech_id) : undefined}
                    selected={selectedId === ro.id}
                    onSelect={onSelect}
                    pxWidth={(ro.end - ro.start) * pxPerMinute}
                  />
                ))}
              </div>
            </div>
          )
        })}

        {nowVisible && (
          <div className="pointer-events-none absolute inset-y-0 right-0 z-10" style={{ left: LABEL_W }} aria-hidden="true">
            <div className="absolute inset-y-0 w-px bg-brand" style={{ left: `${pct(clock)}%` }}>
              <span className="absolute -top-1 left-1/2 size-2 -translate-x-1/2 rounded-full bg-brand ring-2 ring-surface" />
            </div>
          </div>
        )}
      </div>
    </div>
  )
}
