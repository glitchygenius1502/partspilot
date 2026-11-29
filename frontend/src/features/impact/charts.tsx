/**
 * Small, hand-built SVG charts for the Impact page (no chart library).
 * Emphasis form: PartsPilot in the accent, the baseline in a recessive gray; thin marks, hairline
 * grid, a crosshair tooltip, direct end labels plus a legend, and a table view for every chart.
 */
import { useEffect, useId, useMemo, useRef, useState } from "react"

import { fmtClock } from "@/lib/time"
import { cn } from "@/lib/utils"

export interface Series {
  key: string
  name: string
  color: string // a CSS color (use the --chart-* tokens)
  points: { x: number; y: number }[]
}

function useWidth<T extends HTMLElement>(): [React.RefObject<T | null>, number] {
  const ref = useRef<T>(null)
  const [width, setWidth] = useState(0)
  useEffect(() => {
    const el = ref.current
    if (!el) return
    const ro = new ResizeObserver(([e]) => setWidth(Math.floor(e!.contentRect.width)))
    ro.observe(el)
    return () => ro.disconnect()
  }, [])
  return [ref, width]
}

function niceMax(v: number): number {
  if (v <= 0) return 1
  const p = 10 ** Math.floor(Math.log10(v))
  for (const m of [1, 1.5, 2, 2.5, 3, 4, 5, 6, 8, 10]) if (m * p >= v) return m * p
  return 10 * p
}

export function Legend({ items }: { items: { name: string; color: string; kind?: "line" | "rect" }[] }) {
  return (
    <ul className="flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-fg-2">
      {items.map((i) => (
        <li key={i.name} className="flex items-center gap-1.5">
          {i.kind === "rect" ? (
            <span className="size-2.5 rounded-xs" style={{ background: i.color }} aria-hidden="true" />
          ) : (
            <span className="h-0.5 w-3.5 rounded-full" style={{ background: i.color }} aria-hidden="true" />
          )}
          {i.name}
        </li>
      ))}
    </ul>
  )
}

/** Cumulative-through-the-day line chart (x in minutes after midnight). */
export function DayLines({
  series,
  format,
  tick = format,
  label,
  height = 200,
}: {
  series: Series[]
  format: (v: number) => string
  tick?: (v: number) => string
  label: string
  height?: number
}) {
  const [box, width] = useWidth<HTMLDivElement>()
  const [hover, setHover] = useState<number | null>(null)
  const clipId = useId()
  const xs = series.flatMap((s) => s.points.map((p) => p.x))
  const x0 = Math.min(...xs)
  const x1 = Math.max(...xs)
  const yMax = niceMax(Math.max(...series.flatMap((s) => s.points.map((p) => p.y)), 0))
  const top = 10
  const h = height - top - 24
  const sy = (y: number) => top + h - (y / yMax) * h
  const ends = series.map((s) => ({ s, p: s.points[s.points.length - 1]! })).sort((a, b) => sy(a.p.y) - sy(b.p.y))
  // Direct end labels only when they separate; otherwise the legend and tooltip carry identity.
  const labelsFit = ends.every((e, i) => i === 0 || sy(e.p.y) - sy(ends[i - 1]!.p.y) >= 26)
  const pad = { l: 46, r: labelsFit ? 132 : 14, t: top, b: 24 }
  const w = Math.max(0, width - pad.l - pad.r)
  const sx = (x: number) => pad.l + ((x - x0) / Math.max(1, x1 - x0)) * w
  const ticksY = [0, yMax / 2, yMax]
  const ticksX = useMemo(() => {
    const out: number[] = []
    for (let t = Math.ceil(x0 / 120) * 120; t <= x1; t += 120) out.push(t)
    return out
  }, [x0, x1])
  const xsSorted = useMemo(() => [...new Set(xs)].sort((a, b) => a - b), [xs])
  const nearest = (px: number) => {
    let best = xsSorted[0] ?? x0
    for (const x of xsSorted) if (Math.abs(sx(x) - px) < Math.abs(sx(best) - px)) best = x
    return best
  }
  return (
    <div ref={box} className="relative">
      {width > 0 && (
        <svg
          width={width}
          height={height}
          role="img"
          aria-label={`${label}: ${series.map((s) => `${s.name} ends at ${format(s.points.at(-1)?.y ?? 0)}`).join("; ")}`}
          onPointerMove={(e) => {
            const r = (e.currentTarget as SVGSVGElement).getBoundingClientRect()
            setHover(nearest(e.clientX - r.left))
          }}
          onPointerLeave={() => setHover(null)}
          className="block touch-none"
        >
          <defs>
            <clipPath id={clipId}>
              <rect x={pad.l} y={0} width={w} height={height} />
            </clipPath>
          </defs>
          {ticksY.map((t) => (
            <g key={t}>
              <line x1={pad.l} x2={pad.l + w} y1={sy(t)} y2={sy(t)} stroke="var(--border)" strokeWidth={1} />
              <text x={pad.l - 6} y={sy(t)} dy="0.32em" textAnchor="end" className="fill-fg-3 font-mono text-[10px] tabular">
                {tick(t)}
              </text>
            </g>
          ))}
          {ticksX.map((t) => (
            <text key={t} x={sx(t)} y={height - 6} textAnchor="middle" className="fill-fg-3 font-mono text-[10px] tabular">
              {fmtClock(t).replace(":00", "").replace(" ", "").toLowerCase()}
            </text>
          ))}
          <g clipPath={`url(#${clipId})`}>
            {series.map((s) => (
              <polyline
                key={s.key}
                fill="none"
                stroke={s.color}
                strokeWidth={2}
                strokeLinejoin="round"
                strokeLinecap="round"
                points={s.points.map((p) => `${sx(p.x)},${sy(p.y)}`).join(" ")}
              />
            ))}
          </g>
          {ends.map(({ s, p }) => (
            <g key={s.key}>
              <circle cx={sx(p.x)} cy={sy(p.y)} r={4} fill={s.color} stroke="var(--surface)" strokeWidth={2} />
              {labelsFit && (
                <text x={sx(p.x) + 9} y={sy(p.y)} dy="0.32em" className="fill-foreground text-[11px]">
                  <tspan className="font-medium">{format(p.y)}</tspan>
                  <tspan className="fill-fg-3"> {s.name}</tspan>
                </text>
              )}
            </g>
          ))}
          {hover != null && (
            <g pointerEvents="none">
              <line x1={sx(hover)} x2={sx(hover)} y1={pad.t} y2={pad.t + h} stroke="var(--fg-4)" strokeWidth={1} />
              {series.map((s) => {
                const p = s.points.find((q) => q.x === hover)
                return p ? <circle key={s.key} cx={sx(p.x)} cy={sy(p.y)} r={4} fill={s.color} stroke="var(--surface)" strokeWidth={2} /> : null
              })}
            </g>
          )}
        </svg>
      )}
      {hover != null && width > 0 && (
        <div
          className="pointer-events-none absolute top-1 z-10 min-w-[150px] rounded-md border border-border bg-surface px-2.5 py-2 text-xs shadow-md"
          style={{ left: Math.min(Math.max(0, sx(hover) + 10), width - 170) }}
          role="status"
        >
          <div className="mb-1 font-mono text-2xs text-fg-3 tabular">{fmtClock(hover)}</div>
          {series.map((s) => {
            const p = s.points.find((q) => q.x === hover)
            return (
              <div key={s.key} className="flex items-center gap-2">
                <span className="h-0.5 w-3 rounded-full" style={{ background: s.color }} aria-hidden="true" />
                <span className="font-mono font-medium text-foreground tabular">{p ? format(p.y) : "–"}</span>
                <span className="text-fg-3">{s.name}</span>
              </div>
            )
          })}
        </div>
      )}
    </div>
  )
}

/** Distribution of one per-day value, one hue, with a zero line and the mean marked. */
export function Histogram({
  values,
  binWidth,
  format,
  label,
  color = "var(--chart-accent)",
  height = 180,
}: {
  values: number[]
  binWidth: number
  format: (v: number) => string
  label: string
  color?: string
  height?: number
}) {
  const [box, width] = useWidth<HTMLDivElement>()
  const [hover, setHover] = useState<number | null>(null)
  const pad = { l: 34, r: 28, t: 16, b: 26 }
  const lo = Math.floor(Math.min(0, ...values) / binWidth) * binWidth
  const hi = Math.ceil(Math.max(0, ...values) / binWidth) * binWidth || binWidth
  const bins = useMemo(() => {
    const out: { from: number; to: number; n: number }[] = []
    for (let b = lo; b < hi; b += binWidth) out.push({ from: b, to: b + binWidth, n: 0 })
    for (const v of values) {
      const i = Math.min(out.length - 1, Math.floor((v - lo) / binWidth))
      if (out[i]) out[i].n += 1
    }
    return out
  }, [values, lo, hi, binWidth])
  const nMax = niceMax(Math.max(1, ...bins.map((b) => b.n)))
  const w = Math.max(0, width - pad.l - pad.r)
  const h = height - pad.t - pad.b
  const sx = (v: number) => pad.l + ((v - lo) / (hi - lo)) * w
  const sy = (n: number) => pad.t + h - (n / nMax) * h
  const slot = w / Math.max(1, bins.length)
  const barW = Math.min(24, Math.max(2, slot - 2))
  const mean = values.reduce((s, v) => s + v, 0) / Math.max(1, values.length)

  return (
    <div ref={box} className="relative">
      {width > 0 && (
        <svg width={width} height={height} role="img" aria-label={`${label}: ${values.length} days, mean ${format(mean)}`} className="block">
          {[0, nMax / 2, nMax].map((t) => (
            <g key={t}>
              <line x1={pad.l} x2={pad.l + w} y1={sy(t)} y2={sy(t)} stroke="var(--border)" strokeWidth={1} />
              <text x={pad.l - 6} y={sy(t)} dy="0.32em" textAnchor="end" className="fill-fg-3 font-mono text-[10px] tabular">
                {t}
              </text>
            </g>
          ))}
          {bins.map((b, i) => {
            const x = pad.l + i * slot + (slot - barW) / 2
            const top = sy(b.n)
            const bh = pad.t + h - top
            return (
              <g key={b.from} onPointerEnter={() => setHover(i)} onPointerLeave={() => setHover(null)}>
                <rect x={pad.l + i * slot} y={pad.t} width={slot} height={h} fill="transparent" />
                {b.n > 0 && (
                  <path
                    d={`M${x},${pad.t + h} v${-Math.max(0, bh - 4)} q0,-4 4,-4 h${barW - 8} q4,0 4,4 v${Math.max(0, bh - 4)} z`}
                    fill={color}
                    opacity={hover == null || hover === i ? 1 : 0.55}
                  />
                )}
              </g>
            )
          })}
          {lo < 0 && (
            <g>
              <line x1={sx(0)} x2={sx(0)} y1={pad.t - 6} y2={pad.t + h} stroke="var(--fg-3)" strokeWidth={1} />
              <text x={sx(0)} y={pad.t - 8} textAnchor="middle" className="fill-fg-3 text-[10px]">
                no difference
              </text>
            </g>
          )}
          <g>
            <line x1={sx(mean)} x2={sx(mean)} y1={pad.t - 2} y2={pad.t + h} stroke="var(--foreground)" strokeWidth={1} strokeDasharray="0" />
            <text x={sx(mean) + 5} y={pad.t + 8} className="fill-foreground text-[11px] font-medium">
              mean {format(mean)}
            </text>
          </g>
          {[lo, (lo + hi) / 2, hi].map((t, i) => (
            <text key={t} x={sx(t)} y={height - 7} textAnchor={i === 0 ? "start" : i === 2 ? "end" : "middle"} className="fill-fg-3 font-mono text-[10px] tabular">
              {format(t)}
            </text>
          ))}
        </svg>
      )}
      {hover != null && bins[hover] && (
        <div
          className="pointer-events-none absolute top-0 z-10 rounded-md border border-border bg-surface px-2.5 py-1.5 text-xs shadow-md"
          style={{ left: Math.min(Math.max(0, pad.l + hover * slot), width - 170) }}
          role="status"
        >
          <span className="font-mono font-medium text-foreground tabular">{bins[hover].n} days</span>
          <span className="text-fg-3">
            {" "}
            {format(bins[hover].from)} to {format(bins[hover].to)}
          </span>
        </div>
      )}
    </div>
  )
}

export function TableToggle({ open, onToggle, className }: { open: boolean; onToggle: () => void; className?: string }) {
  return (
    <button type="button" onClick={onToggle} aria-expanded={open} className={cn("text-xs text-fg-3 underline-offset-2 hover:text-foreground hover:underline", className)}>
      {open ? "Hide table" : "Show as table"}
    </button>
  )
}
