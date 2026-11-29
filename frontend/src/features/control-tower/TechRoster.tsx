import { LightningIcon } from "@phosphor-icons/react"

import { AlignmentIcon } from "@/components/domain/BayTypeIcon"
import { Skeleton } from "@/components/ui/skeleton"
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip"
import type { RepairOrder, Technician } from "@/lib/api/types"
import { fmtClock } from "@/lib/time"
import { cn, initials } from "@/lib/utils"

const LEVEL_LABEL: Record<string, string> = { A: "Master", B: "Line", C: "Maintenance" }
const CLOSED = new Set(["done", "cancelled", "no_show"])

type Tone = "busy" | "free" | "break" | "stalled" | "off"

function activity(tech: Technician, ros: RepairOrder[], clock: number): { text: string; tone: Tone } {
  if (!tech.available) return { text: "Unavailable today", tone: "off" }
  if (clock < tech.shift.start) return { text: `Starts ${fmtClock(tech.shift.start)}`, tone: "off" }
  if (clock >= tech.shift.end) return { text: "Off shift", tone: "off" }
  if (tech.shift.breaks.some((b) => b.start <= clock && clock < b.end)) return { text: "On lunch", tone: "break" }
  const mine = ros
    .filter((r) => r.tech_id === tech.id && r.start != null && r.end != null && !CLOSED.has(r.status))
    .sort((a, b) => a.start! - b.start!)
  const current = mine.find((r) => r.start! <= clock && clock < r.end! && r.status !== "waiting_on_parts")
  if (current) return { text: `RO ${current.number} until ${fmtClock(current.end!)}`, tone: "busy" }
  const stalled = mine.find((r) => r.status === "waiting_on_parts")
  const next = mine.find((r) => r.start! > clock)
  if (stalled) {
    return { text: `Free · RO ${stalled.number} waiting on parts${next ? ` · next ${fmtClock(next.start!)}` : ""}`, tone: "stalled" }
  }
  if (next) return { text: `Free until ${fmtClock(next.start!)}`, tone: "free" }
  return { text: "Nothing booked for the rest of the day", tone: "free" }
}

function utilization(tech: Technician, ros: RepairOrder[]): number {
  const shift = tech.shift.end - tech.shift.start - tech.shift.breaks.reduce((s, b) => s + (b.end - b.start), 0)
  const booked = ros
    .filter((r) => r.tech_id === tech.id && r.start != null && r.end != null)
    .reduce((s, r) => s + (r.end! - r.start!), 0)
  return shift > 0 ? Math.min(1, booked / shift) : 0
}

const TONE_CLASS: Record<Tone, string> = {
  busy: "text-fg-2",
  free: "text-warn",
  break: "text-fg-3",
  stalled: "text-danger",
  off: "text-fg-4",
}

export function TechRoster({
  techs,
  ros,
  clock,
  loading,
  hideHeader = false,
}: {
  techs: Technician[] | undefined
  ros: RepairOrder[]
  clock: number
  loading: boolean
  hideHeader?: boolean
}) {
  return (
    <section className="flex min-h-0 flex-1 flex-col" aria-label="Technicians">
      {!hideHeader && (
        <div className="flex h-9 shrink-0 items-center justify-between border-b border-border px-4">
          <span className="text-2xs font-medium tracking-wide text-fg-3 uppercase">Technicians</span>
          <span className="text-2xs text-fg-3">Select a job for details</span>
        </div>
      )}
      <ul className="min-h-0 flex-1 overflow-auto">
        {loading &&
          Array.from({ length: 6 }, (_, i) => (
            <li key={i} className="flex items-center gap-3 border-b border-border px-4 py-3">
              <Skeleton className="size-7 rounded-full" />
              <div className="flex-1 space-y-1.5">
                <Skeleton className="h-3 w-24" />
                <Skeleton className="h-2.5 w-36" />
              </div>
            </li>
          ))}
        {techs?.map((t) => {
          const act = activity(t, ros, clock)
          const util = utilization(t, ros)
          return (
            <li key={t.id} className="border-b border-border px-4 py-2.5">
              <div className="flex items-center gap-3">
                <span className="grid size-7 shrink-0 place-items-center rounded-full bg-surface-3 text-2xs font-semibold text-fg-2">
                  {initials(t.name)}
                </span>
                <div className="min-w-0 flex-1 leading-tight">
                  <div className="flex items-center gap-1.5">
                    <span className="truncate text-sm font-medium text-foreground">{t.name}</span>
                    {t.certs.includes("ev") && (
                      <Tooltip>
                        <TooltipTrigger asChild>
                          <LightningIcon weight="fill" className="size-3.5 text-info" aria-label="EV certified" />
                        </TooltipTrigger>
                        <TooltipContent>EV / high-voltage certified</TooltipContent>
                      </Tooltip>
                    )}
                    {t.certs.includes("alignment") && (
                      <Tooltip>
                        <TooltipTrigger asChild>
                          <span aria-label="Alignment certified">
                            <AlignmentIcon className="size-3.5 text-fg-3" />
                          </span>
                        </TooltipTrigger>
                        <TooltipContent>Alignment certified</TooltipContent>
                      </Tooltip>
                    )}
                    <span className="ml-auto font-mono text-2xs text-fg-3 tabular">
                      {LEVEL_LABEL[t.level]} ({t.level}) · {Math.round(t.efficiency * 100)}%
                    </span>
                  </div>
                  <div className={cn("mt-0.5 truncate text-xs", TONE_CLASS[act.tone])}>{act.text}</div>
                </div>
              </div>
              <div className="mt-2 flex items-center gap-2 pl-10">
                <div className="h-1 flex-1 overflow-hidden rounded-full bg-surface-3" aria-hidden="true">
                  <div className="h-full rounded-full bg-fg-4" style={{ width: `${util * 100}%` }} />
                </div>
                <span className="w-20 text-right font-mono text-2xs text-fg-3 tabular">{Math.round(util * 100)}% booked</span>
              </div>
            </li>
          )
        })}
      </ul>
    </section>
  )
}
