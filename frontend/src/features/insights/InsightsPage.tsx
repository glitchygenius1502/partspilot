import { ArrowRightIcon, ArrowUUpLeftIcon, BrainIcon, ClockCountdownIcon, CopyIcon, PackageIcon, TrendUpIcon } from "@phosphor-icons/react"
import { useQuery } from "@tanstack/react-query"
import { useState } from "react"
import { Link } from "react-router"
import { toast } from "sonner"

import { PAGE_BODY } from "@/components/common/page"
import { PageHeader } from "@/components/common/PageHeader"
import { Button } from "@/components/ui/button"
import { Skeleton } from "@/components/ui/skeleton"
import { TableToggle } from "@/features/impact/charts"
import { api } from "@/lib/api/client"
import type { HeatRow, Insights } from "@/lib/api/types"
import { useSession } from "@/lib/session"
import { QueryError } from "@/components/common/QueryError"
import { cn } from "@/lib/utils"
import { inr } from "@/lib/time"

const money = (v: number) => inr.format(Math.round(v))
const pct = (v: number) => `${Math.round(v * 100)}%`

function useInsights(storeId: string | undefined) {
  const sid = useSession((s) => s.sessionId)
  return useQuery({
    queryKey: ["insights", sid, storeId],
    queryFn: () => api.get<Insights>(`/api/stores/${storeId}/insights`),
    enabled: !!sid && !!storeId,
  })
}

function Kpi({ label, value, note }: { label: string; value: string; note: string }) {
  return (
    <div className="min-w-0 flex-1 border-r border-border px-5 py-3 last:border-r-0">
      <div className="text-2xs font-medium tracking-wide text-fg-3 uppercase">{label}</div>
      <div className="mt-1 font-mono text-[1.75rem] leading-8 font-semibold tracking-[-0.04em] text-foreground tabular">{value}</div>
      <div className="truncate text-xs text-fg-3">{note}</div>
    </div>
  )
}

function Section({ icon, title, note, action, children }: { icon: React.ReactNode; title: string; note?: string; action?: React.ReactNode; children: React.ReactNode }) {
  return (
    <section className="overflow-hidden rounded-2xl border border-border bg-surface shadow-[0_20px_50px_-36px_rgb(0_0_0/0.6)]">
      <header className="flex items-center gap-3 border-b border-border px-5 py-3">
        <h2 className="flex items-center gap-2.5 text-sm font-semibold text-foreground">
          <span className="grid size-7 place-items-center rounded-lg bg-brand-soft text-brand-ink [&_svg]:size-4" aria-hidden="true">
            {icon}
          </span>
          {title}
        </h2>
        {note && <p className="min-w-0 flex-1 truncate text-xs text-fg-3">{note}</p>}
        {action && <div className="ml-auto shrink-0">{action}</div>}
      </header>
      <div className="p-5">{children}</div>
    </section>
  )
}

/** One hue, light → dark: how many times a part class stalled a job that day. */
const STEPS = [
  { min: 0, label: "0", fill: "var(--surface-2)" },
  { min: 1, label: "1", fill: "color-mix(in oklab, var(--chart-accent) 28%, var(--surface))" },
  { min: 2, label: "2", fill: "color-mix(in oklab, var(--chart-accent) 52%, var(--surface))" },
  { min: 4, label: "4", fill: "color-mix(in oklab, var(--chart-accent) 76%, var(--surface))" },
  { min: 6, label: "6+", fill: "var(--chart-accent)" },
]
const stepOf = (n: number) => [...STEPS].reverse().find((s) => n >= s.min) ?? STEPS[0]!

function Heatmap({ rows, days }: { rows: HeatRow[]; days: number }) {
  const [hover, setHover] = useState<{ row: HeatRow; day: number } | null>(null)
  const [table, setTable] = useState(false)
  return (
    <div>
      <div className="mb-3 flex items-center gap-4 text-2xs text-fg-3">
        <span>Stalls per day</span>
        <span className="flex items-center gap-1">
          {STEPS.map((s) => (
            <span key={s.label} className="flex items-center gap-1">
              <span className="size-3 rounded-[3px] border border-border" style={{ background: s.fill }} />
              {s.label}
            </span>
          ))}
        </span>
        <span className="ml-auto font-mono tabular">{hover ? `${hover.row.label} · day ${hover.day + 1} · ${hover.row.counts[hover.day]} stall${hover.row.counts[hover.day] === 1 ? "" : "s"}` : `${days} days`}</span>
        <TableToggle open={table} onToggle={() => setTable((v) => !v)} />
      </div>
      {table ? (
        <table className="w-full text-sm">
          <caption className="sr-only">Stalls by part over the last {days} days</caption>
          <thead>
            <tr className="text-left text-2xs text-fg-3 uppercase">
              <th className="py-1.5 font-medium">Part</th>
              <th className="py-1.5 text-right font-medium">Stalls</th>
              <th className="py-1.5 text-right font-medium">Days with one</th>
              <th className="py-1.5 text-right font-medium">Worst day</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-border">
            {rows.map((r) => (
              <tr key={r.part_class}>
                <td className="py-1.5 text-foreground">{r.label}</td>
                <td className="py-1.5 text-right font-mono tabular">{r.total}</td>
                <td className="py-1.5 text-right font-mono tabular">{r.counts.filter((c) => c > 0).length}</td>
                <td className="py-1.5 text-right font-mono tabular">{Math.max(...r.counts)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      ) : (
        <div className="grid grid-cols-[9rem_minmax(0,1fr)_3rem] items-center gap-x-3 gap-y-1" role="img" aria-label={`Heatmap of stalls by part over ${days} days`} onMouseLeave={() => setHover(null)}>
          {rows.map((r) => (
            <div key={r.part_class} className="contents">
              <span className="truncate text-xs text-fg-2">{r.label}</span>
              <div className="grid gap-[2px]" style={{ gridTemplateColumns: `repeat(${r.counts.length}, minmax(0, 1fr))` }}>
                {r.counts.map((n, d) => (
                  <span
                    key={d}
                    onMouseEnter={() => setHover({ row: r, day: d })}
                    className={cn("h-4 rounded-[2px]", hover?.row === r && hover.day === d && "ring-2 ring-foreground/60")}
                    style={{ background: stepOf(n).fill }}
                  />
                ))}
              </div>
              <span className="text-right font-mono text-xs text-fg-2 tabular">{r.total}</span>
            </div>
          ))}
        </div>
      )}
    </div>
  )
}

const SOURCE: Record<string, string> = {
  unsolved: "Not solved the same day",
  oem: "OEM order",
  vendor: "Aftermarket vendor",
  sister_store: "Sister store",
  network_store: "Network partner",
  superseded: "Superseded stock",
}

/** What PartsPilot learned from the store's own history. */
/** Hand the list to whoever places stock orders and returns (it pastes into the DMS). */
function copyList(title: string, lines: string[]) {
  const text = [title, ...lines].join("\n")
  navigator.clipboard
    .writeText(text)
    .then(() => toast.success("Copied", { description: `${lines.length} line${lines.length === 1 ? "" : "s"}, ready to paste into a stock order` }))
    .catch(() => toast.error("Couldn't copy", { description: "Your browser blocked the clipboard." }))
}

function PartLink({ partNo }: { partNo: string }) {
  return (
    <Link to={`/app/network?part=${encodeURIComponent(partNo)}`} className="text-2xs text-brand-ink hover:underline">
      Who has it
    </Link>
  )
}

export function InsightsPage() {
  const persona = useSession((s) => s.persona)
  const { data: d, isLoading, isError, error, refetch } = useInsights(persona?.store_id)
  const stockValue = d?.stocking.reduce((a, s) => a + s.value_per_year, 0) ?? 0
  const agingValue = d?.aging.reduce((a, s) => a + s.value, 0) ?? 0
  const better = d?.model ? 1 - d.model.brier_learned / d.model.brier_rule : 0

  const maxStalls = Math.max(1, ...(d?.stocking ?? []).map((x) => x.stalls))
  const maxWorth = Math.max(1, ...(d?.stocking ?? []).map((x) => x.value_per_year))
  return (
    <div className="flex h-full flex-col">
      <PageHeader title="Insights" meta={d ? `What ${d.history_days} days of history teach PartsPilot` : undefined} />
      {isError ? (
        <QueryError what="insights" error={error} onRetry={() => void refetch()} className="m-6" />
      ) : isLoading || !d ? (
        <div className="space-y-4 p-6">
          <Skeleton className="h-20 rounded-xl" />
          <Skeleton className="h-72 rounded-xl" />
        </div>
      ) : (
        <div className="min-h-0 flex-1 overflow-auto">
          <div className="flex shrink-0 border-b border-border bg-surface">
            <Kpi label="Stalls before PartsPilot" value={d.stalls.toLocaleString("en-IN")} note={`on ${d.stall_days} of ${d.history_days} days, every one found at the lift`} />
            <Kpi label="Each stall cost" value={money(d.gp_per_stall)} note="labour gross profit (100-day Monte Carlo)" />
            <Kpi label="Stock to keep" value={String(d.stocking.length)} note={`parts that keep running short · up to ${money(stockValue)}/yr`} />
            <Kpi label="Aging stock" value={String(d.aging.length)} note={`${money(agingValue)} near the end of its OEM return window`} />
          </div>

          <div className={cn(PAGE_BODY, "space-y-5")}>
            {!d.covers_store && (
              <p className="rounded-lg border border-border bg-surface px-4 py-3 text-sm text-fg-2">
                The simulated history covers Downtown, the group's main store. Aging stock below is for the whole group.
              </p>
            )}
            {d.stocking.length > 0 && (
              <Section
                icon={<PackageIcon />}
                title="Keep more on the shelf"
                note="Parts that stalled jobs again and again. Ranked by stalls avoided per rupee of stock."
                action={
                  <Button size="xs" variant="outline" onClick={() => copyList("Stock order (PartsPilot Insights)", d.stocking.map((x) => `${x.part_no}  ${x.description}  keep at least ${x.keep} (now ${x.keep_now})`))}>
                    <CopyIcon /> Copy as stock order
                  </Button>
                }
              >
                <table className="w-full text-sm">
                  <thead>
                    <tr className="text-left text-2xs text-fg-3 uppercase">
                      <th className="pb-2 font-medium">Part</th>
                      <th className="pb-2 text-right font-medium">Short on</th>
                      <th className="pb-2 text-right font-medium">Stalls</th>
                      <th className="pb-2 text-right font-medium">Busy day needs</th>
                      <th className="pb-2 text-right font-medium">Keep at least</th>
                      <th className="pb-2 text-right font-medium">Stock to add</th>
                      <th className="pb-2 text-right font-medium">Worth up to</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-border">
                    {d.stocking.map((s) => (
                      <tr key={s.part_no} className="transition-colors hover:bg-surface-2/50">
                        <td className="py-2">
                          <div className="text-foreground">{s.description}</div>
                          <div className="flex items-center gap-2 font-mono text-2xs text-fg-3">
                            {s.part_no} <PartLink partNo={s.part_no} />
                          </div>
                        </td>
                        <td className="py-2 text-right font-mono text-fg-2 tabular">
                          {s.days_short}/{d.history_days} days
                        </td>
                        <td className="py-2 text-right font-mono tabular">
                          <span className="inline-flex items-center justify-end gap-2">
                            <span className="h-1.5 w-16 overflow-hidden rounded-full bg-surface-3" aria-hidden="true">
                              <span className="block h-full rounded-full bg-danger/70" style={{ width: `${(s.stalls / maxStalls) * 100}%` }} />
                            </span>
                            {s.stalls}
                          </span>
                        </td>
                        <td className="py-2 text-right font-mono text-fg-2 tabular">{s.busy_day_demand}</td>
                        <td className="py-2 text-right font-mono tabular">
                          <span className="text-fg-3">{s.keep_now} →</span> <span className="font-semibold text-foreground">{s.keep}</span>
                        </td>
                        <td className="py-2 text-right font-mono text-fg-2 tabular">
                          {money(s.added_cost)} <span className="text-fg-4">({money(s.holding_per_year)}/yr)</span>
                        </td>
                        <td className="py-2 text-right font-mono font-medium text-ok tabular">
                          <span className="inline-flex items-center justify-end gap-2">
                            <span className="h-1.5 w-16 overflow-hidden rounded-full bg-surface-3" aria-hidden="true">
                              <span className="block h-full rounded-full bg-ok/70" style={{ width: `${(s.value_per_year / maxWorth) * 100}%` }} />
                            </span>
                            {money(s.value_per_year)}/yr
                          </span>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
                <p className="mt-3 max-w-[120ch] text-xs leading-relaxed text-fg-3">
                  "Keep at least" covers the busiest day in ten. Worth up to: the stalls it would have avoided (80% of them, since a heavy day can still run out), each valued at the labour gross profit on the line it stopped and never more than the {money(d.gp_per_stall)} an average stall cost, less a year of holding cost (25% of the part's cost). PartsPilot's live sourcing already rescues most of these; stocking means there's nothing to rescue.
                </p>
              </Section>
            )}

            {d.aging.length > 0 && (
              <Section
                icon={<ClockCountdownIcon />}
                title="Aging stock"
                note="Units nearing the end of the OEM return window. Move them where jobs need them, or send them back."
                action={
                  <Button
                    size="xs"
                    variant="outline"
                    onClick={() =>
                      copyList(
                        "Aging stock: moves and returns (PartsPilot Insights)",
                        d.aging.map((a) => `${a.qty} × ${a.part_no}  ${a.description}  ${a.store_name} → ${a.move_to_name ?? "return to OEM"}  (${a.return_by_days} days left)`)
                      )
                    }
                  >
                    <CopyIcon /> Copy moves and returns
                  </Button>
                }
              >
                <ul className="divide-y divide-border">
                  {d.aging.map((a) => (
                    <li key={`${a.store_id}:${a.part_no}`} className="flex items-center gap-4 py-2.5 text-sm">
                      <div className="w-56 min-w-0">
                        <div className="truncate text-foreground">
                          {a.qty} × {a.description}
                        </div>
                        <div className="flex items-center gap-2 font-mono text-2xs text-fg-3">
                          {a.part_no} <PartLink partNo={a.part_no} />
                        </div>
                      </div>
                      <div className="flex w-56 items-center gap-1.5 text-fg-2">
                        {a.store_name}
                        {a.move_to_name ? (
                          <>
                            <ArrowRightIcon className="size-3.5 text-fg-3" /> <span className="font-medium text-foreground">{a.move_to_name}</span>
                          </>
                        ) : (
                          <>
                            <ArrowUUpLeftIcon className="size-3.5 text-fg-3" /> <span className="text-foreground">Return to OEM</span>
                          </>
                        )}
                      </div>
                      <div className="min-w-0 flex-1 truncate text-xs text-fg-3">{a.why}</div>
                      <div className={cn("w-24 text-right font-mono text-xs tabular", a.return_by_days <= 14 ? "text-danger" : a.return_by_days <= 45 ? "text-warn" : "text-fg-2")}>
                        {a.return_by_days} days left
                      </div>
                      <div className="w-20 text-right font-mono text-fg-2 tabular">{money(a.value)}</div>
                    </li>
                  ))}
                </ul>
              </Section>
            )}

            {d.heat.length > 0 && (
              <Section icon={<TrendUpIcon />} title="Where shortages hit" note={`The ${d.heat.length} parts that stalled jobs most, day by day, before PartsPilot`}>
                <Heatmap rows={d.heat} days={d.history_days} />
              </Section>
            )}

            {d.sources.length > 0 && (
              <Section icon={<ArrowRightIcon />} title="How shortages got solved before PartsPilot" note="Found at the lift, then someone went looking">
                <ul className="space-y-2.5">
                  {d.sources.map((s) => (
                    <li key={s.source} className="grid grid-cols-[12rem_minmax(0,1fr)_11rem] items-center gap-3 text-sm">
                      <span className="text-fg-2">{SOURCE[s.source] ?? s.source}</span>
                      <span className="h-3 rounded-r-[4px] bg-chart-accent" style={{ width: `${Math.max(2, s.share * 100)}%` }} />
                      <span className="text-right font-mono text-xs text-fg-2 tabular">
                        {pct(s.share)} · {s.shortages}
                        {s.median_minutes != null ? ` · ${s.median_minutes} min` : ""}
                      </span>
                    </li>
                  ))}
                </ul>
                {d.caught_early_with != null && (
                  <p className="mt-4 rounded-md bg-surface-2 px-3 py-2 text-sm text-foreground">
                    With PartsPilot, {pct(d.caught_early_with)} of shortages are caught at booking or write-up instead of at the lift, and a source is
                    chosen in a median {d.minutes_to_source_with?.toFixed(1)} min (vs {Math.round(d.minutes_to_source_before ?? 0)} min before).
                  </p>
                )}
              </Section>
            )}

            {d.model && (
              <Section
                icon={<BrainIcon />}
                title="Learned add-on rates"
                note={`How often "while we're in there" work really turns up, learned from ${d.model.history_days} days`}
              >
                <p className="mb-4 max-w-[110ch] text-sm text-fg-2">
                  On {d.model.test_jobs} jobs the model never saw, the learned rates beat the rules of thumb by{" "}
                  <span className="font-semibold text-foreground">{pct(better)}</span> (Brier score {d.model.brier_rule.toFixed(3)} → {d.model.brier_learned.toFixed(3)}). Each RO's "Likely findings" now shows the learned rate, so the parts desk stages for what really turns up here rather than for the rule of thumb.
                </p>
                <ul className="space-y-2" aria-label="Rule of thumb vs learned rate">
                  {d.model.rates.map((r) => (
                    <li key={r.op_code + r.jobs} className="grid grid-cols-[14rem_minmax(0,1fr)_10rem] items-center gap-3 text-sm">
                      <span className="truncate text-fg-2">{r.description}</span>
                      <span className="relative h-5">
                        <span className="absolute top-1/2 h-px w-full -translate-y-1/2 bg-border" />
                        <span
                          className="absolute top-1/2 h-1.5 -translate-y-1/2 rounded-full bg-chart-accent/30"
                          style={{ left: `${(r.ci95[0] ?? 0) * 100}%`, width: `${Math.max(0.5, ((r.ci95[1] ?? 0) - (r.ci95[0] ?? 0)) * 100)}%` }}
                        />
                        <span className="absolute top-1/2 size-3 -translate-1/2 rounded-full border-2 border-fg-3 bg-surface" style={{ left: `${r.rule * 100}%` }} title={`Rule of thumb ${pct(r.rule)}`} />
                        <span className="absolute top-1/2 size-3 -translate-1/2 rounded-full border-2 border-surface bg-chart-accent" style={{ left: `${r.learned * 100}%` }} title={`Learned ${pct(r.learned)}`} />
                      </span>
                      <span className="text-right font-mono text-xs text-fg-2 tabular">
                        {pct(r.rule)} → <span className="font-semibold text-foreground">{pct(r.learned)}</span> · {r.found}/{r.jobs}
                      </span>
                    </li>
                  ))}
                </ul>
                <div className="mt-3 flex items-center gap-4 text-2xs text-fg-3">
                  <span className="flex items-center gap-1.5">
                    <span className="size-2.5 rounded-full border-2 border-fg-3" /> Rule of thumb
                  </span>
                  <span className="flex items-center gap-1.5">
                    <span className="size-2.5 rounded-full bg-chart-accent" /> Learned rate
                  </span>
                  <span className="flex items-center gap-1.5">
                    <span className="h-1.5 w-4 rounded-full bg-chart-accent/30" /> 95% interval
                  </span>
                  <span className="ml-auto">Scale 0–100% · {d.model.method}</span>
                </div>
              </Section>
            )}
          </div>
        </div>
      )}
    </div>
  )
}
