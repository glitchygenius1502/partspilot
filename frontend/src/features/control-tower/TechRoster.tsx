import { LightningIcon } from "@phosphor-icons/react"

import { AlignmentIcon } from "@/components/domain/BayTypeIcon"
import { Skeleton } from "@/components/ui/skeleton"
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip"
import type { Technician } from "@/lib/api/types"
import { fmtClock } from "@/lib/time"
import { initials } from "@/lib/utils"

const LEVEL_LABEL: Record<string, string> = { A: "Master", B: "Line", C: "Maintenance" }

export function TechRoster({ techs, loading }: { techs: Technician[] | undefined; loading: boolean }) {
  return (
    <aside className="flex min-h-0 flex-col border-l border-border bg-surface" aria-label="Technicians">
      <div className="flex h-9 shrink-0 items-center justify-between border-b border-border px-4">
        <span className="text-2xs font-medium tracking-wide text-fg-3 uppercase">Technicians</span>
        <span className="font-mono text-2xs text-fg-3 tabular">{techs?.length ?? "–"} on shift</span>
      </div>
      <ul className="min-h-0 flex-1 overflow-auto">
        {loading &&
          Array.from({ length: 6 }, (_, i) => (
            <li key={i} className="flex items-center gap-3 border-b border-border px-4 py-3">
              <Skeleton className="size-7 rounded-full" />
              <div className="flex-1 space-y-1.5">
                <Skeleton className="h-3 w-24" />
                <Skeleton className="h-2.5 w-32" />
              </div>
            </li>
          ))}
        {techs?.map((t) => (
          <li key={t.id} className="flex items-center gap-3 border-b border-border px-4 py-2.5">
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
              </div>
              <div className="truncate text-xs text-fg-3">
                {LEVEL_LABEL[t.level]} ({t.level}) · {Math.round(t.efficiency * 100)}%
              </div>
            </div>
            <span className="font-mono text-2xs whitespace-nowrap text-fg-3 tabular">
              {fmtClock(t.shift.start, { suffix: false })}–{fmtClock(t.shift.end, { suffix: false })}
            </span>
          </li>
        ))}
      </ul>
    </aside>
  )
}
