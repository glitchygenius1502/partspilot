import { CalendarBlankIcon } from "@phosphor-icons/react"
import { useMemo } from "react"

import { BAY_TYPE_LABEL, BayTypeIcon } from "@/components/domain/BayTypeIcon"
import { Skeleton } from "@/components/ui/skeleton"
import type { Bay } from "@/lib/api/types"
import { fmtClock, fmtHourTick } from "@/lib/time"
import { cn } from "@/lib/utils"

export const DAY_START = 420 // 7:00
export const DAY_END = 1110 // 18:30
const ROW_H = 44
const LABEL_W = 168

const BAY_ORDER: Record<string, number> = { general: 0, alignment: 1, ev_hv: 2, express: 3 }

function pct(t: number) {
  return ((t - DAY_START) / (DAY_END - DAY_START)) * 100
}

export function BayBoard({
  bays,
  loading,
  clock,
  openTime,
  closeTime,
}: {
  bays: Bay[] | undefined
  loading: boolean
  clock: number
  openTime: number
  closeTime: number
}) {
  const ordered = useMemo(
    () => [...(bays ?? [])].sort((a, b) => (BAY_ORDER[a.type] ?? 9) - (BAY_ORDER[b.type] ?? 9) || a.id.localeCompare(b.id, undefined, { numeric: true })),
    [bays]
  )
  const hours = useMemo(() => {
    const out: number[] = []
    for (let t = Math.ceil(DAY_START / 60) * 60; t <= DAY_END; t += 60) out.push(t)
    return out
  }, [])
  const nowVisible = clock >= DAY_START && clock <= DAY_END

  return (
    <div className="relative flex min-h-0 flex-col" role="grid" aria-label="Bay timeline">
      {/* Time axis */}
      <div className="sticky top-0 z-20 flex h-9 shrink-0 border-b border-border bg-surface/95 backdrop-blur" role="row">
        <div role="columnheader" style={{ width: LABEL_W }} className="flex shrink-0 items-center border-r border-border px-4 text-2xs font-medium tracking-wide text-fg-3 uppercase">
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
        {/* Closed hours shading + hour lines */}
        <div className="pointer-events-none absolute inset-y-0 right-0" style={{ left: LABEL_W }} aria-hidden="true">
          <div className="absolute inset-y-0 left-0 bg-surface-2/50" style={{ width: `${pct(openTime)}%` }} />
          <div className="absolute inset-y-0 right-0 bg-surface-2/50" style={{ left: `${pct(closeTime)}%` }} />
          {hours.map((t) => (
            <div key={t} className="absolute inset-y-0 w-px bg-border" style={{ left: `${pct(t)}%` }} />
          ))}
          {nowVisible && (
            <div className="absolute inset-y-0 z-10 w-px bg-brand" style={{ left: `${pct(clock)}%` }}>
              <span className="absolute -top-px left-1/2 size-2 -translate-x-1/2 rounded-full bg-brand" />
            </div>
          )}
        </div>

        {loading &&
          Array.from({ length: 8 }, (_, i) => (
            <div key={i} className="flex border-b border-border" style={{ height: ROW_H }}>
              <div style={{ width: LABEL_W }} className="flex shrink-0 items-center gap-2 border-r border-border px-4">
                <Skeleton className="size-4" />
                <Skeleton className="h-3 w-20" />
              </div>
            </div>
          ))}

        {ordered.map((bay) => (
          <div key={bay.id} role="row" className="group flex border-b border-border" style={{ height: ROW_H }}>
            <div
              role="rowheader"
              style={{ width: LABEL_W }}
              className="flex shrink-0 items-center gap-2.5 border-r border-border bg-surface px-4"
              title={`${bay.name} · ${BAY_TYPE_LABEL[bay.type]} · ${bay.equipment.join(", ")}`}
            >
              <BayTypeIcon type={bay.type} className={cn("text-fg-3", bay.type === "ev_hv" && "text-info")} />
              <div className="min-w-0 leading-tight">
                <div className="truncate text-sm font-medium text-foreground">{bay.name}</div>
                <div className="truncate text-2xs text-fg-3">{BAY_TYPE_LABEL[bay.type]}</div>
              </div>
            </div>
            <div role="gridcell" className="relative flex-1 transition-colors group-hover:bg-surface-2/40" />
          </div>
        ))}

        {!loading && ordered.length > 0 && (
          <div className="pointer-events-none absolute inset-y-0 right-0 grid place-items-center" style={{ left: LABEL_W }}>
            <div className="pointer-events-auto flex items-center gap-3 rounded-lg border border-border bg-surface/95 px-4 py-3 shadow-float backdrop-blur">
              <CalendarBlankIcon className="size-5 text-fg-3" />
              <div>
                <div className="text-sm font-medium text-foreground">No work scheduled yet</div>
                <div className="text-xs text-fg-3">
                  Shop opens {fmtClock(openTime)}. Appointments appear here as they're booked.
                </div>
              </div>
            </div>
          </div>
        )}
      </div>
    </div>
  )
}
