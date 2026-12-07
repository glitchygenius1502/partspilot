import { ArrowClockwiseIcon, ChartLineUpIcon, FlaskIcon, InfoIcon } from "@phosphor-icons/react"
import { useQueryClient } from "@tanstack/react-query"
import { useState } from "react"

import { AiMark } from "@/components/brand/AiMark"
import { EmptyState } from "@/components/common/EmptyState"
import { Aurora } from "@/components/brand/Backdrop"
import { PAGE_BODY } from "@/components/common/page"
import { PageHeader } from "@/components/common/PageHeader"
import { QueryError } from "@/components/common/QueryError"
import { Button } from "@/components/ui/button"
import { Skeleton } from "@/components/ui/skeleton"
import type { Kpis, Sample } from "@/lib/api/types"
import { useSession } from "@/lib/session"
import { simKeys, useImpactReport, useImpactToday, type ImpactReport, type Summary } from "@/lib/sim"
import { fmtClock, inr, lakh } from "@/lib/time"
import { cn } from "@/lib/utils"

import { DayLines, Histogram, Legend, TableToggle, type Series } from "./charts"

const WITH = "With PartsPilot"
const WITHOUT = "Today's way"
const ACCENT = "var(--chart-accent)"
const BASE = "var(--chart-base)"
const hours = (v: number) => `${v.toFixed(1)} h`
const minutes = (v: number | null | undefined) => (v == null ? "–" : `${Math.round(v)} min`)
const pct = (v: number) => `${Math.round(v * 100)}%`

type Better = "higher" | "lower"

function Delta({ diff, better, format }: { diff: number; better: Better; format: (v: number) => string }) {
  if (Math.abs(diff) < 1e-9) return <span className="text-xs text-fg-3">no change</span>
  const good = better === "higher" ? diff > 0 : diff < 0
  return (
    <span className={cn("text-xs font-medium tabular", good ? "text-ok" : "text-danger")}>
      {diff > 0 ? "+" : "−"}
      {format(Math.abs(diff))}
    </span>
  )
}

interface TileSpec {
  label: string
  value: (k: Kpis) => number | null
  show: (k: Kpis) => string
  format: (v: number) => string
  better: Better
  note?: string
}

const TILES: TileSpec[] = [
  { label: "Promises kept", value: (k) => k.promises_kept, show: (k) => `${k.promises_kept} of ${k.promises_due}`, format: (v) => `${v}`, better: "higher" },
  { label: "Labour gross profit", value: (k) => k.labor_gross_profit, show: (k) => inr.format(k.labor_gross_profit), format: (v) => inr.format(v), better: "higher" },
  { label: "Idle technician hours", value: (k) => k.idle_tech_hours, show: (k) => hours(k.idle_tech_hours), format: hours, better: "lower" },
  { label: "Jobs stalled for parts", value: (k) => k.stalls, show: (k) => `${k.stalls}`, format: (v) => `${v}`, better: "lower" },
  { label: "Time to source a part", value: (k) => k.median_time_to_source, show: (k) => minutes(k.median_time_to_source), format: (v) => minutes(v), better: "lower", note: "median, from the moment it's seen" },
  { label: "Expedite freight", value: (k) => k.expedite_freight, show: (k) => inr.format(k.expedite_freight), format: (v) => inr.format(v), better: "lower", note: "speed sometimes costs freight" },
]

function Tile({ spec, base, pilot }: { spec: TileSpec; base: Kpis; pilot: Kpis }) {
  const a = spec.value(base)
  const b = spec.value(pilot)
  return (
    <div className="rounded-lg border border-border bg-surface px-4 py-3">
      <div className="text-xs text-fg-3">{spec.label}</div>
      <div className="mt-1 flex items-baseline gap-2">
        <span className="text-xl font-semibold tracking-tight text-foreground">{spec.show(pilot)}</span>
        {a != null && b != null && <Delta diff={b - a} better={spec.better} format={spec.format} />}
      </div>
      <div className="mt-0.5 text-xs text-fg-3">
        {WITHOUT}: <span className="tabular text-fg-2">{spec.show(base)}</span>
        {spec.note && <span className="block text-2xs text-fg-4">{spec.note}</span>}
      </div>
    </div>
  )
}

function lines(base: Sample[], pilot: Sample[], pick: (s: Sample) => number): Series[] {
  return [
    { key: "base", name: WITHOUT, color: BASE, points: base.map((s) => ({ x: s.t, y: pick(s) })) },
    { key: "pilot", name: WITH, color: ACCENT, points: pilot.map((s) => ({ x: s.t, y: pick(s) })) },
  ]
}

function HourlyTable({ base, pilot }: { base: Sample[]; pilot: Sample[] }) {
  return (
    <table className="mt-3 w-full text-left text-xs">
      <thead className="text-2xs tracking-wide text-fg-3 uppercase">
        <tr>
          <th className="py-1 font-medium">Time</th>
          <th className="py-1 text-right font-medium">Work finished, {WITHOUT.toLowerCase()}</th>
          <th className="py-1 text-right font-medium">Work finished, with PartsPilot</th>
          <th className="py-1 text-right font-medium">Idle, {WITHOUT.toLowerCase()}</th>
          <th className="py-1 text-right font-medium">Idle, with PartsPilot</th>
        </tr>
      </thead>
      <tbody className="divide-y divide-border font-mono tabular">
        {pilot.map((p, i) => (
          <tr key={p.t}>
            <td className="py-1">{fmtClock(p.t)}</td>
            <td className="py-1 text-right">{hours(base[i]?.flagged_hours ?? 0)}</td>
            <td className="py-1 text-right">{hours(p.flagged_hours)}</td>
            <td className="py-1 text-right">{hours(base[i]?.idle_tech_hours ?? 0)}</td>
            <td className="py-1 text-right">{hours(p.idle_tech_hours)}</td>
          </tr>
        ))}
      </tbody>
    </table>
  )
}

/** What actually happened in this session up to now: the decisions people and agents made, not a replay. */
function SoFar({ live, clock }: { live: Kpis; clock: number }) {
  const items = [
    { label: "jobs finished", value: String(live.jobs_done) },
    { label: "labour gross profit", value: inr.format(live.labor_gross_profit) },
    { label: "promises kept", value: `${live.promises_kept} of ${live.promises_due}` },
    { label: "stalled for parts", value: String(live.stalls) },
    { label: "idle technician time", value: hours(live.idle_tech_hours) },
  ]
  return (
    <section aria-label="Your session so far" className="rounded-lg border border-border bg-surface px-4 py-3">
      <p className="text-2xs font-medium tracking-wide text-fg-3 uppercase">Your session so far · {fmtClock(clock)} · as you ran it</p>
      <dl className="mt-2 flex flex-wrap gap-x-6 gap-y-2">
        {items.map((i) => (
          <div key={i.label} className="flex items-baseline gap-1.5">
            <dt className="order-2 text-xs text-fg-3">{i.label}</dt>
            <dd className="order-1 font-mono text-sm font-semibold text-foreground tabular">{i.value}</dd>
          </div>
        ))}
      </dl>
    </section>
  )
}

function Today() {
  const { data, isFetching, isError, error, refetch } = useImpactToday()
  const qc = useQueryClient()
  const sid = useSession((s) => s.sessionId)
  const [table, setTable] = useState(false)
  if (isError && !data) {
    return <QueryError what="today's comparison" error={error} onRetry={() => void refetch()} />
  }
  if (!data) {
    return (
      <div className="space-y-3" aria-busy="true">
        <div className="flex items-center gap-2 text-sm text-fg-2">
          <AiMark active className="size-4" /> Playing today twice, once each way, to closing time…
        </div>
        <div className="grid grid-cols-3 gap-3">
          {TILES.map((t) => (
            <Skeleton key={t.label} className="h-[92px]" />
          ))}
        </div>
        <Skeleton className="h-[220px]" />
      </div>
    )
  }
  const base = data.reactive
  const pilot = data.partspilot
  return (
    <div className={cn("space-y-4 transition-opacity", isFetching && "opacity-60")}>
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-fg-3">
        <span>
          This day, played to closing time twice: once as dealers work today, once with PartsPilot. Both include{" "}
          {data.events_replayed === 1 ? "the 1 thing" : `the ${data.events_replayed} things`} that happened in this session
          {data.scripted_ahead ? ` and the ${data.scripted_ahead} story moment${data.scripted_ahead === 1 ? "" : "s"} still to come` : ""}.
        </span>
        <Button size="xs" variant="ghost" onClick={() => qc.invalidateQueries({ queryKey: simKeys.today(sid) })} disabled={isFetching}>
          <ArrowClockwiseIcon /> {isFetching ? "Running…" : "Run again"}
        </Button>
      </div>
      <SoFar live={data.live} clock={data.clock} />
      <div className="grid grid-cols-2 gap-3 xl:grid-cols-3">
        {TILES.map((t) => (
          <Tile key={t.label} spec={t} base={base.kpis} pilot={pilot.kpis} />
        ))}
      </div>
      <div className="rounded-lg border border-border bg-surface px-4 pt-3 pb-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h3 className="text-sm font-medium text-foreground">Through the day</h3>
          <div className="flex items-center gap-4">
            <Legend items={[{ name: WITH, color: ACCENT }, { name: WITHOUT, color: BASE }]} />
            <TableToggle open={table} onToggle={() => setTable((v) => !v)} />
          </div>
        </div>
        <div className="mt-3 grid gap-6 lg:grid-cols-2">
          <figure>
            <figcaption className="mb-1 text-xs text-fg-3">Work finished (flat-rate hours flagged)</figcaption>
            <DayLines label="Work finished" series={lines(base.hourly, pilot.hourly, (s) => s.flagged_hours)} format={hours} tick={(v) => `${Math.round(v)} h`} />
          </figure>
          <figure>
            <figcaption className="mb-1 text-xs text-fg-3">Technician time lost to idle bays</figcaption>
            <DayLines label="Idle technician hours" series={lines(base.hourly, pilot.hourly, (s) => s.idle_tech_hours)} format={hours} tick={(v) => `${Math.round(v)} h`} />
          </figure>
        </div>
        {table && <HourlyTable base={base.hourly} pilot={pilot.hourly} />}
      </div>
    </div>
  )
}

interface Row {
  label: string
  key: string
  format: (v: number) => string
  better: Better
  note?: string
}

const ROWS: Row[] = [
  { label: "Labour gross profit per day", key: "labor_gross_profit", format: (v) => inr.format(v), better: "higher" },
  { label: "Promises kept", key: "promise_kept_rate", format: pct, better: "higher" },
  { label: "Idle technician hours", key: "idle_tech_hours", format: hours, better: "lower" },
  { label: "Jobs stalled for parts", key: "stalls", format: (v) => v.toFixed(1), better: "lower" },
  { label: "Shortages caught before the bay", key: "caught_early_rate", format: pct, better: "higher" },
  { label: "Time to source a part (median)", key: "median_time_to_source", format: (v) => minutes(v), better: "lower" },
  { label: "Expedite freight per day", key: "expedite_freight", format: (v) => inr.format(v), better: "lower" },
  {
    label: "Re-plan changes a customer feels",
    key: "customer_moves",
    format: (v) => v.toFixed(1),
    better: "lower",
    note: "A wait 15+ minutes longer, a car due back after its promise, or “not today”. Today's way never re-plans; its delays show up as missed promises instead.",
  },
]

function Range({ s, format }: { s: Summary | undefined; format: (v: number) => string }) {
  if (!s || !s.n) return <span className="text-fg-4">–</span>
  return (
    <span className="block whitespace-nowrap">
      <span className="block text-foreground">{format(s.mean)}</span>
      <span className="block text-2xs text-fg-3">
        {format(s.p10)} – {format(s.p90)}
      </span>
    </span>
  )
}

function ManyDays({ report }: { report: ImpactReport }) {
  const [table, setTable] = useState(false)
  const diffs = report.per_day.map((d) => (d.partspilot_labor_gross_profit ?? 0) - (d.reactive_labor_gross_profit ?? 0))
  const wins = diffs.filter((d) => d > 0).length
  return (
    <div className="space-y-4">
      <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.15fr)] lg:items-start">
        <div className="rounded-lg border border-border bg-surface px-4 pt-3 pb-4">
          <div className="flex items-center justify-between">
            <h3 className="text-sm font-medium text-foreground">Extra labour gross profit, day by day</h3>
            <TableToggle open={table} onToggle={() => setTable((v) => !v)} />
          </div>
          <p className="mt-0.5 text-xs text-fg-3">
            PartsPilot earned more on {wins} of {diffs.length} days. Each bar counts days.
          </p>
          <div className="mt-3">
            <Histogram values={diffs} binWidth={1000} format={(v) => inr.format(v)} label="Daily difference in labour gross profit" />
          </div>
          {table && (
            <div className="mt-3 max-h-48 overflow-auto">
              <table className="w-full text-left font-mono text-xs tabular">
                <thead className="text-2xs tracking-wide text-fg-3 uppercase">
                  <tr>
                    <th className="py-1 font-medium">Day</th>
                    <th className="py-1 text-right font-medium">{WITHOUT}</th>
                    <th className="py-1 text-right font-medium">{WITH}</th>
                    <th className="py-1 text-right font-medium">Difference</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border">
                  {report.per_day.map((d, i) => (
                    <tr key={d.seed}>
                      <td className="py-1">#{d.seed}</td>
                      <td className="py-1 text-right">{inr.format(d.reactive_labor_gross_profit ?? 0)}</td>
                      <td className="py-1 text-right">{inr.format(d.partspilot_labor_gross_profit ?? 0)}</td>
                      <td className="py-1 text-right">{inr.format(diffs[i] ?? 0)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
        <div className="overflow-hidden rounded-lg border border-border bg-surface">
          <table className="w-full text-left text-xs">
            <caption className="border-b border-border px-4 py-2.5 text-left text-sm font-medium text-foreground">
              Average day, with the middle 80% of days
            </caption>
            <thead className="bg-surface-2/60 text-2xs tracking-wide text-fg-3 uppercase">
              <tr>
                <th className="px-4 py-2 font-medium">Measure</th>
                <th className="py-2 pr-5 font-medium">{WITHOUT}</th>
                <th className="py-2 pr-5 font-medium">{WITH}</th>
                <th className="py-2 pr-4 text-right font-medium">Difference (95% CI)</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border tabular">
              {ROWS.map((r) => {
                const d = report.delta[r.key]
                return (
                  <tr key={r.key}>
                    <td className="px-4 py-2 font-sans text-fg-2">
                      {r.label}
                      {r.note && <span className="mt-0.5 block max-w-[220px] text-2xs leading-snug text-fg-4">{r.note}</span>}
                    </td>
                    <td className="py-2 pr-5">
                      <Range s={report.policies.reactive[r.key]} format={r.format} />
                    </td>
                    <td className="py-2 pr-5">
                      <Range s={report.policies.partspilot[r.key]} format={r.format} />
                    </td>
                    <td className="py-2 pr-4 text-right">
                      {d?.n ? (
                        <span className="block whitespace-nowrap">
                          <span className="block">
                            <Delta diff={d.mean} better={r.better} format={r.format} />
                          </span>
                          <span className="block text-2xs text-fg-3">
                            {r.format(d.ci95[0])} to {r.format(d.ci95[1])}
                          </span>
                        </span>
                      ) : (
                        "–"
                      )}
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
      </div>
      <details className="rounded-lg border border-border bg-surface px-4 py-3 text-xs text-fg-2">
        <summary className="cursor-pointer text-sm font-medium text-foreground">How these days were simulated</summary>
        <p className="mt-2 max-w-3xl leading-relaxed">{report.method}</p>
        <div className="mt-3 grid gap-4 md:grid-cols-2">
          <div>
            <div className="text-2xs font-medium tracking-wide text-fg-3 uppercase">{WITHOUT}</div>
            <ul className="mt-1 list-disc space-y-1 pl-4">
              {report.assumptions.baseline.map((a) => (
                <li key={a}>{a}</li>
              ))}
            </ul>
          </div>
          <div>
            <div className="text-2xs font-medium tracking-wide text-fg-3 uppercase">{WITH}</div>
            <ul className="mt-1 list-disc space-y-1 pl-4">
              {report.assumptions.partspilot.map((a) => (
                <li key={a}>{a}</li>
              ))}
            </ul>
          </div>
        </div>
        <p className="mt-3 max-w-[120ch] text-fg-3">
          {report.assumptions.economics} {report.assumptions.annualized} {report.assumptions.synthetic} Generated{" "}
          {new Date(report.generated_at).toLocaleDateString()} · {report.days} days.
        </p>
      </details>
    </div>
  )
}

export function ImpactPage() {
  const { data: report, isLoading, isError } = useImpactReport()
  const gp = report?.delta.labor_gross_profit
  return (
    <div className="flex h-full min-h-0 flex-col">
      <PageHeader title="Impact" meta="The same day, with and without PartsPilot" />
      <div className="min-h-0 flex-1 overflow-auto">
        <div className={cn(PAGE_BODY, "space-y-8")}>
          <section
            data-tour="impact-hero"
            aria-labelledby="hero"
            className="glass relative overflow-hidden rounded-3xl p-7 shadow-[0_30px_80px_-40px_rgb(0_0_0/0.7)]"
          >
            <Aurora intensity={0.6} />
            <div className="relative flex flex-wrap items-end justify-between gap-8">
              <div>
                <h2 id="hero" className="text-sm text-fg-2">
                  Extra labour gross profit per store, per year
                </h2>
                {report?.annual_labor_gp ? (
                  <>
                    <div className="mt-2 text-[clamp(3rem,6vw,4.75rem)] leading-none font-semibold tracking-[-0.045em] tabular">
                      <span className="text-grad">+{lakh(report.annual_labor_gp.mean)}</span>
                    </div>
                    <p className="mt-3 text-sm text-fg-2">
                      {gp && `+${inr.format(gp.mean)} a day on average (95% CI ${inr.format(gp.ci95[0])} to ${inr.format(gp.ci95[1])}) across ${report.days} simulated days.`}
                    </p>
                    <ul className="mt-5 flex flex-wrap gap-2 text-xs">
                      {(() => {
                        const days = report.per_day.filter((d) => (d.partspilot_labor_gross_profit ?? 0) > (d.reactive_labor_gross_profit ?? 0)).length
                        const kept = [report.policies.reactive.promise_kept_rate, report.policies.partspilot.promise_kept_rate]
                        const stalls = [report.policies.reactive.stalls, report.policies.partspilot.stalls]
                        return [
                          `Ahead on ${days} of ${report.days} days`,
                          kept[0]?.n && kept[1]?.n ? `Promises kept ${pct(kept[0].mean)} → ${pct(kept[1].mean)}` : null,
                          stalls[0]?.n && stalls[1]?.n ? `Stalls a day ${stalls[0].mean.toFixed(1)} → ${stalls[1].mean.toFixed(1)}` : null,
                        ]
                          .filter(Boolean)
                          .map((t) => (
                            <li key={t} className="rounded-full border border-[var(--glass-line)] bg-surface/60 px-3 py-1 font-medium text-foreground">
                              {t}
                            </li>
                          ))
                      })()}
                    </ul>
                  </>
                ) : isLoading ? (
                  <Skeleton className="mt-2 h-14 w-72" />
                ) : (
                  <p className="mt-2 text-sm text-fg-3">The many-days report hasn't been generated yet.</p>
                )}
              </div>
              <p className="flex max-w-xs items-start gap-2 text-xs leading-relaxed text-fg-2">
                <InfoIcon className="mt-0.5 size-4 shrink-0" />
                Computed by simulation, not assumed: every day is played twice with the same appointments, stock, surprises and people.
              </p>
            </div>
          </section>

          <section aria-labelledby="today-h" className="space-y-3">
            <h2 id="today-h" className="flex items-center gap-2 text-base font-semibold text-foreground">
              <ChartLineUpIcon className="size-5 text-fg-3" /> Today, at Downtown
            </h2>
            <Today />
          </section>

          <section aria-labelledby="many-h" className="space-y-3">
            <h2 id="many-h" className="flex items-center gap-2 text-base font-semibold text-foreground">
              <FlaskIcon className="size-5 text-fg-3" /> Across {report?.days ?? 100} ordinary days
            </h2>
            {report ? (
              <ManyDays report={report} />
            ) : isError ? (
              <EmptyState icon={<FlaskIcon />} title="No many-days report yet">
                Run <code className="font-mono">uv run python -m app.sim.montecarlo</code> in the backend to generate it.
              </EmptyState>
            ) : (
              <Skeleton className="h-72" />
            )}
          </section>
        </div>
      </div>
    </div>
  )
}
