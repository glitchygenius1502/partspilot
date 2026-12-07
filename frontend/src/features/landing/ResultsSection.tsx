import { motion } from "motion/react"

import type { S } from "@/lib/api/types"

import { Aurora } from "@/components/brand/Backdrop"
import { Reveal, SectionHead } from "./Reveal"
import { inr, lakh } from "@/lib/time"

type Summary = S["PublicSummary"]

const money = (v: number) => inr.format(Math.round(v))
const pct = (v: number) => `${Math.round(v * 100)}%`
/** One decimal, rounded half up (2.15 → "2.2"; toFixed would give float's "2.1"). */
const one = (v: number) => (Math.round(v * 10 + 1e-9) / 10).toFixed(1)

type Row = { label: string; before: number; after: number; show: (v: number) => string; max: number; better: "up" | "down" }

function Compare({ row, i }: { row: Row; i: number }) {
  const w = (v: number) => `${Math.max(2, Math.min(100, (v / row.max) * 100))}%`
  return (
    <Reveal delay={i * 0.06} className="rounded-2xl border border-border bg-surface/80 p-5">
      <div className="text-sm font-medium text-foreground">{row.label}</div>
      <div className="mt-4 space-y-2.5">
        {[
          { who: "Today", v: row.before, cls: "bg-fg-4/45" },
          { who: "With PartsPilot", v: row.after, cls: "bg-[linear-gradient(90deg,var(--grad-1),var(--grad-2))]" },
        ].map((b, j) => (
          <div key={b.who} className="grid grid-cols-[110px_1fr_auto] items-center gap-3">
            <span className="text-xs text-fg-3">{b.who}</span>
            <span className="h-2.5 overflow-hidden rounded-full bg-surface-3">
              <motion.span
                className={`block h-full rounded-full ${b.cls}`}
                initial={{ width: 0 }}
                whileInView={{ width: w(b.v) }}
                viewport={{ once: true, amount: 0.6 }}
                transition={{ duration: 1, delay: 0.15 + j * 0.25, ease: [0.16, 1, 0.3, 1] }}
              />
            </span>
            <span className={`font-mono text-sm tabular ${j ? "font-semibold text-foreground" : "text-fg-3"}`}>{row.show(b.v)}</span>
          </div>
        ))}
      </div>
    </Reveal>
  )
}

export function ResultsSection({ s }: { s: Summary | undefined }) {
  const rows: Row[] = s
    ? [
        { label: "Promise times kept", before: s.promises_kept.before, after: s.promises_kept.after, show: pct, max: 1, better: "up" },
        { label: "Jobs stalled a day", before: s.stalls_per_day.before, after: s.stalls_per_day.after, show: one, max: s.stalls_per_day.before, better: "down" },
        {
          label: "Minutes to choose a source",
          before: s.minutes_to_source.before,
          after: s.minutes_to_source.after,
          show: (v) => `${v < 10 ? one(v) : Math.round(v)} min`,
          max: s.minutes_to_source.before,
          better: "down",
        },
        { label: "Idle technician hours a day", before: s.idle_hours_per_day.before, after: s.idle_hours_per_day.after, show: (v) => `${one(v)} h`, max: s.idle_hours_per_day.before, better: "down" },
      ]
    : []
  return (
    <section id="results" className="relative overflow-hidden border-b border-border bg-surface">
      <Aurora intensity={0.55} />
      <div className="relative mx-auto max-w-7xl px-5 py-24">
        <SectionHead
          eyebrow="Results"
          title="Measured, not promised."
          lede={`${s ? `${s.days} simulated days` : "One hundred simulated days"}, each played twice on identical appointments, stock, walk-ins and surprises: once the way dealers work today, once with PartsPilot.`}
        />
        <div className="mt-14 grid items-stretch gap-6 lg:grid-cols-[minmax(0,5fr)_minmax(0,7fr)]">
          <Reveal className="glass relative flex flex-col justify-between overflow-hidden rounded-3xl p-8">
            <div>
              <p className="text-sm text-fg-2">Extra labour gross profit, per store</p>
              <p className="mt-2 font-mono text-[clamp(3.5rem,7vw,5.5rem)] leading-none font-semibold tracking-[-0.05em] tabular">
                <span className="text-grad">{s ? `+${money(s.gp_per_day.mean)}` : "—"}</span>
              </p>
              <p className="mt-1 text-lg text-fg-2">a day</p>
              {s && (
                <p className="mt-4 font-mono text-sm text-fg-3 tabular">
                  95% CI {money(s.gp_per_day.lo)} to {money(s.gp_per_day.hi)} · about {lakh(s.gp_per_year.mean)} a year
                </p>
              )}
            </div>
            {s && (
              <div className="mt-8">
                <div className="flex items-baseline justify-between text-sm">
                  <span className="text-fg-2">Days PartsPilot came out ahead</span>
                  <span className="font-mono font-semibold tabular">
                    {s.days_won} of {s.days}
                  </span>
                </div>
                {/* one tick per simulated day */}
                <div className="mt-3 grid grid-cols-[repeat(50,minmax(0,1fr))] gap-[3px]" aria-hidden="true">
                  {Array.from({ length: s.days }, (_, d) => (
                    <motion.span
                      key={d}
                      className={`h-3 rounded-[2px] ${d < s.days_won ? "bg-brand" : "bg-fg-4/40"}`}
                      initial={{ opacity: 0, scaleY: 0.3 }}
                      whileInView={{ opacity: 1, scaleY: 1 }}
                      viewport={{ once: true }}
                      transition={{ delay: 0.2 + d * 0.008, duration: 0.25 }}
                    />
                  ))}
                </div>
                <p className="mt-3 text-xs text-fg-3">{pct(s.caught_early)} of shortages caught before the lift, at booking or write-up.</p>
              </div>
            )}
          </Reveal>
          <div className="grid gap-4 sm:grid-cols-2">
            {rows.map((r, i) => (
              <Compare key={r.label} row={r} i={i} />
            ))}
          </div>
        </div>
        <p className="mt-8 max-w-3xl text-xs leading-relaxed text-fg-3">
          Synthetic dealership (three stores plus two network partners), priced for the Indian market: labour at ₹1,200/h with 60% gross margin, parts at Indian MRPs. The baseline
          orders parts when the job stalls and calls sister stores by phone; the comparison is paired by day. Reproduce it with{" "}
          <code className="font-mono">python -m app.sim.montecarlo --days 100</code>.
        </p>
      </div>
    </section>
  )
}
