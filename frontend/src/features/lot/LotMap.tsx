import type { LotCar, LotStage, LotView } from "@/lib/api/types"
import { STAGE } from "@/lib/lot"
import { cn } from "@/lib/utils"

/** The lot from above: zones, rows and spots, each car tinted by its stage. A spot that hasn't
 *  been seen in a week carries a small warning dot. Tapping a car selects it. */
export function LotMap({
  view,
  selected,
  onSelect,
  dim,
  zoneLabel,
  compact = false,
}: {
  view: LotView
  selected?: string | null
  onSelect: (car: LotCar) => void
  dim?: (car: LotCar) => boolean // filtered out: shown faintly so the layout stays put
  zoneLabel: (zone: string, name: string, n: number) => string
  compact?: boolean
}) {
  const at = new Map(view.cars.map((c) => [`${c.zone}-${c.row}-${c.spot}`, c]))
  return (
    <div className={cn("space-y-4", compact && "space-y-3")}>
      {Object.entries(view.zones).map(([zone, [name, rows, perRow]]) => {
        const n = view.cars.filter((c) => c.zone === zone).length
        return (
          <section key={zone} aria-label={zoneLabel(zone, name, n)}>
            <h3 className="mb-1.5 flex items-baseline gap-2 text-2xs font-medium tracking-wide text-fg-3 uppercase">
              <span className="font-mono text-fg-2">{zone}</span> {zoneLabel(zone, name, n)}
            </h3>
            <div className="space-y-1">
              {Array.from({ length: rows }, (_, r) => (
                <div key={r} className="flex items-center gap-1">
                  <span className="w-4 shrink-0 text-right font-mono text-2xs text-fg-4 tabular" aria-hidden="true">
                    {r + 1}
                  </span>
                  <div className="grid flex-1 gap-1" style={{ gridTemplateColumns: `repeat(${perRow}, minmax(0, 1fr))` }}>
                    {Array.from({ length: perRow }, (_, s) => {
                      const car = at.get(`${zone}-${r + 1}-${s + 1}`)
                      if (!car)
                        return <span key={s} className={cn("rounded-[3px] border border-dashed border-border", compact ? "h-7" : "h-10")} aria-hidden="true" />
                      const on = selected === car.stock_no
                      return (
                        <button
                          key={s}
                          type="button"
                          onClick={() => onSelect(car)}
                          aria-label={`${car.stock_no} ${car.label} ${car.color}, ${STAGE[car.stage as LotStage].label}, ${car.place}`}
                          aria-pressed={on}
                          className={cn(
                            "relative flex items-center justify-center rounded-[3px] border font-mono text-[0.625rem] leading-none text-foreground transition-[opacity,box-shadow] outline-none focus-visible:ring-2 focus-visible:ring-ring",
                            compact ? "h-7" : "h-10",
                            STAGE[car.stage as LotStage].fill,
                            on && "ring-2 ring-brand ring-offset-1 ring-offset-background",
                            dim?.(car) && "opacity-25"
                          )}
                        >
                          {!compact && <span className="truncate px-0.5">{car.stock_no.replace("RO ", "")}</span>}
                          {car.seen_days_ago >= 7 && (
                            <span className="absolute -top-0.5 -right-0.5 size-1.5 rounded-full bg-warn ring-1 ring-background" aria-hidden="true" />
                          )}
                        </button>
                      )
                    })}
                  </div>
                </div>
              ))}
            </div>
          </section>
        )
      })}
    </div>
  )
}

export function StageLegend({ stages, label }: { stages: LotStage[]; label: (s: LotStage) => string }) {
  return (
    <ul className="flex flex-wrap gap-x-3 gap-y-1 text-2xs text-fg-3">
      {stages.map((s) => (
        <li key={s} className="flex items-center gap-1.5">
          <span className={cn("size-2.5 rounded-[2px] border", STAGE[s].fill)} aria-hidden="true" />
          {label(s)}
        </li>
      ))}
      <li className="flex items-center gap-1.5">
        <span className="size-1.5 rounded-full bg-warn" aria-hidden="true" /> 7+ days unseen
      </li>
    </ul>
  )
}
