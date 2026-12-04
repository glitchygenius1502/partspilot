import { ArrowRightIcon, CarIcon, CurrencyDollarIcon, EyeSlashIcon, SealCheckIcon, TagIcon, WarningIcon, WrenchIcon } from "@phosphor-icons/react"
import { useMemo } from "react"
import { useNavigate, useSearchParams } from "react-router"

import { EmptyState } from "@/components/common/EmptyState"
import { PageHeader } from "@/components/common/PageHeader"
import { QueryError } from "@/components/common/QueryError"
import { Stat } from "@/components/common/Stat"
import { StatusDot } from "@/components/common/StatusDot"
import { Button } from "@/components/ui/button"
import { Skeleton } from "@/components/ui/skeleton"
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group"
import { ApiError } from "@/lib/api/client"
import type { LotCar, LotStage } from "@/lib/api/types"
import { translate, type Key } from "@/lib/i18n"
import { RECON_STAGES, STAGE, useLot } from "@/lib/lot"
import { fmtClock, usd } from "@/lib/time"
import { useUi, useViewStoreId } from "@/lib/ui"
import { cn } from "@/lib/utils"

import { CarSheet } from "./CarSheet"
import { LotMap, StageLegend } from "./LotMap"

type Filter = "all" | "recon" | "unseen" | "sale"
const t = (key: Key, vars?: Record<string, string | number>) => translate("en", key, vars) // the office stays English
const PIPELINE: { stage: LotStage; title: string; hint: string }[] = [
  { stage: "needs_recon", title: "Needs recon", hint: "Found on the walk, no job yet" },
  { stage: "recon_queued", title: "Queued", hint: "Recon job open; the dispatcher fills idle bays with it" },
  { stage: "waiting_parts", title: "Waiting on parts", hint: "Started, stopped for a part" },
  { stage: "in_recon", title: "In recon", hint: "In a bay now" },
]

function PipelineCard({ car, onOpen, onRo }: { car: LotCar; onOpen: () => void; onRo?: () => void }) {
  return (
    <li className="rounded-md border border-border bg-surface px-3 py-2">
      <button type="button" onClick={onOpen} className="block w-full text-left focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none">
        <span className="flex items-baseline gap-2">
          <span className="font-mono text-sm font-medium text-foreground">{car.stock_no}</span>
          <span className="min-w-0 truncate text-xs text-fg-2">{car.label}</span>
          <span className="ml-auto shrink-0 font-mono text-2xs text-fg-3 tabular">{car.days_on_lot} d</span>
        </span>
        {(car.recon_note || car.last_note) && <span className="mt-0.5 block truncate text-2xs text-fg-3">{car.recon_note || `“${car.last_note}”`}</span>}
      </button>
      {onRo && car.recon_ro_number && (
        <button type="button" onClick={onRo} className="mt-1 flex items-center gap-1 text-2xs text-brand-ink hover:underline">
          RO {car.recon_ro_number} on the board <ArrowRightIcon className="size-3" />
        </button>
      )}
    </li>
  )
}

/** The office view of the lot: where everything is, the recon pipeline, and what the walk found. */
export function LotScreen() {
  const storeId = useViewStoreId()
  const setViewStore = useUi((s) => s.setViewStore)
  const { data: view, isLoading, isError, error, refetch } = useLot(storeId)
  const [params, setParams] = useSearchParams()
  const navigate = useNavigate()
  const filter = (params.get("show") as Filter | null) ?? "all"
  const selected = params.get("car")
  const set = (k: string, v: string | null) =>
    setParams(
      (p) => {
        if (v == null) p.delete(k)
        else p.set(k, v)
        return p
      },
      { replace: true }
    )
  const cars = useMemo(() => view?.cars ?? [], [view])
  const stock = cars.filter((c) => c.kind !== "service")
  const car = cars.find((c) => c.stock_no === selected) ?? null
  const dim = (c: LotCar) =>
    filter === "recon" ? !RECON_STAGES.includes(c.stage as LotStage) : filter === "unseen" ? c.seen_days_ago < 7 : filter === "sale" ? c.stage !== "front_line" : false
  const openRo = (c: LotCar) => c.recon_ro_id && navigate(`/app/control-tower?ro=${c.recon_ro_id}`)
  const s = view?.summary
  const inRecon = stock.filter((c) => RECON_STAGES.includes(c.stage as LotStage)).length

  // Only Downtown's lot is in the demo: say so and go there, rather than a retry that can't work.
  const noLot = error instanceof ApiError && error.status === 404
  if (isError && !view && noLot) {
    return (
      <div className="flex h-full min-h-0 flex-col">
        <PageHeader title="Lot" />
        <EmptyState
          icon={<CarIcon />}
          title="This store's lot isn't in the demo"
          className="m-6"
          action={
            <Button size="sm" onClick={() => setViewStore("downtown")}>
              View Downtown's lot <ArrowRightIcon />
            </Button>
          }
        >
          Downtown's lot walk, recon pipeline and cars for sale are fully simulated.
        </EmptyState>
      </div>
    )
  }
  if (isError && !view) return <QueryError what="the lot" error={error} onRetry={() => void refetch()} className="m-6" />
  return (
    <div className="flex h-full min-h-0 flex-col">
      <PageHeader
        title="Lot"
        meta={view ? `${stock.length} units · ${cars.length - stock.length} service cars · walked by Jordan Lee` : undefined}
        actions={
          <ToggleGroup type="single" variant="outline" size="sm" value={filter} onValueChange={(v) => v && set("show", v === "all" ? null : v)}>
            <ToggleGroupItem value="all">All</ToggleGroupItem>
            <ToggleGroupItem value="recon">Recon</ToggleGroupItem>
            <ToggleGroupItem value="unseen">Not seen</ToggleGroupItem>
            <ToggleGroupItem value="sale">For sale</ToggleGroupItem>
          </ToggleGroup>
        }
      />
      <div className="flex shrink-0 overflow-x-auto border-b border-border bg-surface">
        <Stat icon={TagIcon} better="up" label="For sale" value={String(s?.by_stage.front_line ?? "…")} hint={`of ${stock.length} units`} tone="ok" />
        <Stat icon={WrenchIcon} better="down" label="In recon" value={String(inRecon)} hint={s ? `avg ${s.recon_days} days on the lot` : undefined} tone={inRecon ? "warn" : undefined} />
        <Stat icon={CurrencyDollarIcon} better="down" label="Recon queue costs" value={s ? usd.format(s.holding_cost_per_day) : "…"} hint="a day, until they're for sale" tone={s?.holding_cost_per_day ? "danger" : undefined} />
        <Stat icon={EyeSlashIcon} better="down" label="Not seen 7+ days" value={String(s?.not_seen.length ?? "…")} hint="walk past these first" tone={s?.not_seen.length ? "warn" : undefined} />
        <Stat icon={SealCheckIcon} label="Sold, awaiting prep" value={String(s?.by_stage.sold ?? 0)} hint="delivery prep (PDI)" />
        <div className="flex-1" />
      </div>

      <div className="grid min-h-0 flex-1 grid-cols-[minmax(0,1fr)_380px] max-lg:grid-cols-1">
        <div className="min-h-0 overflow-auto bg-surface px-6 py-5">
          {isLoading || !view ? (
            <Skeleton className="h-96" />
          ) : (
            <div className="max-w-[1400px] space-y-4">
              <LotMap view={view} selected={selected} onSelect={(c) => set("car", c.stock_no)} dim={filter === "all" ? undefined : dim} zoneLabel={(_z, name, n) => `${name} · ${n}`} />
              <StageLegend stages={["front_line", "needs_recon", "recon_queued", "in_recon", "waiting_parts", "hold", "sold", "service"]} label={(st) => STAGE[st].label} />
            </div>
          )}
        </div>

        <aside className="min-h-0 overflow-y-auto border-l border-border bg-background max-lg:border-t max-lg:border-l-0" aria-label="Recon pipeline">
          <section className="space-y-4 px-4 py-4">
            <h2 className="flex items-center gap-2 text-2xs font-medium tracking-wide text-fg-3 uppercase">
              <CarIcon className="size-3.5" /> Recon pipeline
            </h2>
            {PIPELINE.map((col) => {
              const list = stock.filter((c) => c.stage === col.stage).sort((a, b) => b.days_on_lot - a.days_on_lot)
              return (
                <div key={col.stage}>
                  <h3 className="flex items-center gap-1.5 text-xs font-medium text-foreground">
                    <StatusDot tone={STAGE[col.stage].tone} /> {col.title}
                    <span className="font-mono text-fg-3 tabular">{list.length}</span>
                  </h3>
                  <p className="mb-1.5 text-2xs text-fg-3">{col.hint}</p>
                  {list.length ? (
                    <ul className="space-y-1.5">
                      {list.map((c) => (
                        <PipelineCard key={c.stock_no} car={c} onOpen={() => set("car", c.stock_no)} onRo={c.recon_ro_id ? () => openRo(c) : undefined} />
                      ))}
                    </ul>
                  ) : (
                    <p className="rounded-md border border-dashed border-border px-3 py-2 text-2xs text-fg-3">None</p>
                  )}
                </div>
              )
            })}
          </section>
          {s && s.not_seen.length > 0 && (
            <section className="border-t border-border px-4 py-4">
              <h2 className="mb-2 flex items-center gap-1.5 text-2xs font-medium tracking-wide text-warn uppercase">
                <WarningIcon className="size-3.5" /> Not seen in 7+ days
              </h2>
              <ul className="space-y-1">
                {s.not_seen.map((c) => (
                  <li key={c.stock_no}>
                    <button type="button" onClick={() => set("car", c.stock_no)} className="flex w-full items-baseline gap-2 rounded-sm text-left text-xs hover:underline">
                      <span className="font-mono font-medium text-foreground">{c.stock_no}</span>
                      <span className="min-w-0 truncate text-fg-2">{c.label}</span>
                      <span className="ml-auto shrink-0 text-fg-3">{c.seen_days_ago} days · {c.place}</span>
                    </button>
                  </li>
                ))}
              </ul>
            </section>
          )}
          {view && view.recent.length > 0 && (
            <section className="border-t border-border px-4 py-4">
              <h2 className="mb-2 text-2xs font-medium tracking-wide text-fg-3 uppercase">The walk</h2>
              <ol className="space-y-1.5 text-xs">
                {view.recent.map((n, i) => (
                  <li key={i} className="flex gap-2">
                    <span className={cn("w-16 shrink-0 font-mono text-fg-3 tabular")}>{n.t >= 0 ? fmtClock(n.t) : "yesterday"}</span>
                    <span className="min-w-0 text-fg-2">
                      {n.text} <span className="text-fg-3">· {n.by}</span>
                    </span>
                  </li>
                ))}
              </ol>
            </section>
          )}
        </aside>
      </div>
      <CarSheet
        car={car}
        view={view}
        storeId={storeId}
        onClose={() => set("car", null)}
        t={t}
        side="right"
        extra={(c) =>
          c.recon_ro_id ? (
            <Button size="sm" variant="outline" className="mt-3" onClick={() => openRo(c)}>
              {c.kind === "service" ? `RO ${c.recon_ro_number}` : `Recon RO ${c.recon_ro_number}`} on the board <ArrowRightIcon />
            </Button>
          ) : null
        }
      />
    </div>
  )
}
