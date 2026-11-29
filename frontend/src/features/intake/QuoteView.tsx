import { ClockIcon, PackageIcon, WarningIcon, WrenchIcon } from "@phosphor-icons/react"

import { AiAttribution } from "@/components/brand/AiMark"
import { Badge } from "@/components/ui/badge"
import type { Quote, QuoteOption } from "@/lib/api/types"
import { PART_STATUS } from "@/lib/intake"
import { fmtClock } from "@/lib/time"
import { cn } from "@/lib/utils"

/** What the visit is: the work as PartsPilot read it, and where each part stands. */
export function QuoteSummary({ quote, compact = false }: { quote: Quote; compact?: boolean }) {
  return (
    <div className="space-y-2.5">
      <div className="flex flex-wrap items-center gap-2 text-xs text-fg-2">
        <AiAttribution className="shrink-0">Read by PartsPilot</AiAttribution>
        <span>{quote.matched}</span>
      </div>
      <ul className="divide-y divide-border rounded-md border border-border bg-surface">
        {quote.lines.map((line) => (
          <li key={line.op_code} className="px-3 py-2">
            <div className="flex items-baseline gap-2 text-sm text-foreground">
              <WrenchIcon className="size-3.5 shrink-0 translate-y-0.5 text-fg-3" />
              <span className="min-w-0 flex-1">{line.description}</span>
              <span className="shrink-0 font-mono text-2xs text-fg-3 tabular">{line.hours.toFixed(1)} h</span>
            </div>
            {line.parts.length === 0 ? (
              !compact && <p className="mt-1 pl-5.5 text-2xs text-fg-3">Labour only</p>
            ) : (
              <ul className="mt-1.5 space-y-1 pl-5.5">
                {line.parts.map((p) => {
                  const s = PART_STATUS[p.status]
                  return (
                    <li key={p.part_no} className="flex min-w-0 items-center gap-2 text-2xs">
                      <PackageIcon className="size-3 shrink-0 text-fg-3" />
                      <span className="min-w-0 truncate text-fg-2">{p.description}</span>
                      <Badge variant={s.tone} className="ml-auto shrink-0">
                        {p.status === "on_shelf" ? s.label : `${p.source}${p.ready != null ? ` · ${fmtClock(p.ready)}` : ""}`}
                      </Badge>
                    </li>
                  )
                })}
              </ul>
            )}
          </li>
        ))}
      </ul>
      {quote.warnings.map((w) => (
        <p key={w} className="flex items-start gap-1.5 text-xs text-warn">
          <WarningIcon className="mt-px size-3.5 shrink-0" /> {w}
        </p>
      ))}
    </div>
  )
}

/** The slots on offer, as big tappable cards (a radio group under the hood). */
export function OptionPicker({
  options,
  value,
  onChange,
  disabled,
}: {
  options: QuoteOption[]
  value: string | null
  onChange: (id: string) => void
  disabled?: boolean
}) {
  return (
    <div role="radiogroup" aria-label="Choose a slot" className="grid gap-2 sm:grid-cols-2">
      {options.map((o) => {
        const on = value === o.id
        return (
          <button
            key={o.id}
            type="button"
            role="radio"
            aria-checked={on}
            disabled={disabled}
            onClick={() => onChange(o.id)}
            className={cn(
              "rounded-lg border bg-surface px-3 py-2.5 text-left transition-colors outline-none focus-visible:ring-2 focus-visible:ring-ring disabled:opacity-60",
              on ? "border-brand bg-brand-soft/40" : "border-border hover:border-border-strong"
            )}
          >
            <span className="flex items-center justify-between text-2xs font-medium tracking-wide text-fg-3 uppercase">
              {o.label}
              <span className={cn("size-3 rounded-full border", on ? "border-brand bg-brand" : "border-border-strong")} aria-hidden="true" />
            </span>
            <span className="mt-1 block font-mono text-lg leading-tight text-foreground tabular">{fmtClock(o.start)}</span>
            <span className="block text-xs text-fg-2">
              {o.tech_name.split(" ")[0]} · {o.bay_name}
            </span>
            <span className="mt-1 flex items-center gap-1 text-xs text-foreground">
              <ClockIcon className="size-3.5 text-fg-3" /> Ready by {fmtClock(o.promise)}
            </span>
            {o.note && <span className="mt-1 block text-2xs leading-snug text-fg-3">{o.note}</span>}
          </button>
        )
      })}
    </div>
  )
}
