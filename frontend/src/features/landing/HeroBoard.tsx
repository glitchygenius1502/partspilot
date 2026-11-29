import { useEffect, useState } from "react"

import { cn } from "@/lib/utils"

/**
 * The whole idea in one picture: the same four bays, the same morning. Without PartsPilot the
 * brake job is found short at the lift and Bay 2 sits idle; with it, the pads come from the
 * sister store before the car arrives and a backlog job fills the gap.
 */
const BAYS = ["Bay 1", "Bay 2", "Bay 3", "Express"]
const X0 = 86
const HOUR = 118
const ROW = 46
const TOP = 34
const x = (h: number) => X0 + (h - 8) * HOUR // h in hours since midnight

type Block = { bay: number; from: number; to: number; label: string; tone: "job" | "stall" | "new" | "pulled" }

const BEFORE: Block[] = [
  { bay: 0, from: 8, to: 10.2, label: "RO 4460 · 60K service", tone: "job" },
  { bay: 0, from: 10.4, to: 11.8, label: "RO 4466", tone: "job" },
  { bay: 1, from: 8.25, to: 8.7, label: "RO 4485", tone: "job" },
  { bay: 1, from: 8.7, to: 11.2, label: "Waiting on brake pads", tone: "stall" },
  { bay: 2, from: 8, to: 9.1, label: "RO 4452", tone: "job" },
  { bay: 3, from: 8.1, to: 8.9, label: "Oil", tone: "job" },
  { bay: 3, from: 10.6, to: 11.5, label: "Oil", tone: "job" },
]
const AFTER: Block[] = [
  { bay: 0, from: 8, to: 10.2, label: "RO 4460 · 60K service", tone: "job" },
  { bay: 0, from: 10.4, to: 11.8, label: "RO 4466", tone: "job" },
  { bay: 1, from: 8.25, to: 9.85, label: "RO 4485 · brakes", tone: "job" },
  { bay: 1, from: 10, to: 11.6, label: "Recon I-1023", tone: "pulled" },
  { bay: 2, from: 8, to: 9.1, label: "RO 4452", tone: "job" },
  { bay: 2, from: 9.25, to: 10.5, label: "Walk-in", tone: "new" },
  { bay: 3, from: 8.1, to: 8.9, label: "Oil", tone: "job" },
  { bay: 3, from: 9.0, to: 9.9, label: "Oil · pulled in", tone: "pulled" },
  { bay: 3, from: 10.6, to: 11.5, label: "Oil", tone: "job" },
]

const FILL: Record<Block["tone"], string> = {
  job: "var(--surface-3)",
  stall: "url(#stall)",
  new: "color-mix(in oklab, var(--brand) 22%, var(--surface))",
  pulled: "color-mix(in oklab, var(--brand) 22%, var(--surface))",
}

export function HeroBoard({ className }: { className?: string }) {
  const [after, setAfter] = useState(false)
  const [auto, setAuto] = useState(true)
  useEffect(() => {
    if (!auto || window.matchMedia("(prefers-reduced-motion: reduce)").matches) return
    const id = window.setInterval(() => setAfter((a) => !a), 3800)
    return () => window.clearInterval(id)
  }, [auto])
  const blocks = after ? AFTER : BEFORE
  const W = x(12) + 16
  const H = TOP + BAYS.length * ROW + 30
  return (
    <figure className={cn("rounded-xl border border-border bg-surface p-4 shadow-float", className)}>
      <div className="mb-3 flex items-center justify-between gap-3">
        <div className="inline-flex rounded-md border border-border p-0.5 text-xs" role="radiogroup" aria-label="Compare">
          {[false, true].map((v) => (
            <button
              key={String(v)}
              type="button"
              role="radio"
              aria-checked={after === v}
              onClick={() => {
                setAuto(false)
                setAfter(v)
              }}
              className={cn(
                "rounded-sm px-2.5 py-1 font-medium transition-colors",
                after === v ? (v ? "bg-brand text-primary-foreground" : "bg-surface-3 text-foreground") : "text-fg-3 hover:text-foreground"
              )}
            >
              {v ? "With PartsPilot" : "Without"}
            </button>
          ))}
        </div>
        <span className="font-mono text-2xs text-fg-3 tabular">Downtown · 8 AM–12 PM</span>
      </div>
      <svg viewBox={`0 0 ${W} ${H}`} className="w-full" role="img" aria-label={after ? "With PartsPilot: no idle bay; two extra jobs fit" : "Without: Bay 2 sits idle for 2.5 hours waiting on brake pads"}>
        <defs>
          <pattern id="stall" width="7" height="7" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
            <rect width="7" height="7" fill="var(--danger-soft)" />
            <line x1="0" y1="0" x2="0" y2="7" stroke="var(--danger)" strokeWidth="1.4" opacity="0.55" />
          </pattern>
        </defs>
        {[8, 9, 10, 11, 12].map((h) => (
          <g key={h}>
            <line x1={x(h)} x2={x(h)} y1={TOP - 8} y2={H - 26} stroke="var(--border)" />
            <text x={x(h)} y={TOP - 14} textAnchor="middle" className="fill-fg-4 font-mono text-[10px]">
              {h > 12 ? h - 12 : h}
              {h < 12 ? "a" : "p"}
            </text>
          </g>
        ))}
        {BAYS.map((b, i) => (
          <text key={b} x={0} y={TOP + i * ROW + 25} className="fill-fg-2 text-[12px] font-medium">
            {b}
          </text>
        ))}
        {blocks.map((bk) => (
          <g key={`${bk.bay}-${bk.from}`} className="transition-opacity duration-500">
            <rect
              x={x(bk.from) + 1}
              y={TOP + bk.bay * ROW + 6}
              width={Math.max(4, x(bk.to) - x(bk.from) - 2)}
              height={ROW - 12}
              rx={5}
              fill={FILL[bk.tone]}
              stroke={bk.tone === "stall" ? "var(--danger)" : bk.tone === "job" ? "var(--border-strong)" : "var(--brand)"}
              strokeOpacity={bk.tone === "stall" ? 0.6 : 1}
            />
            <text x={x(bk.from) + 9} y={TOP + bk.bay * ROW + 28} className={cn("text-[11px]", bk.tone === "stall" ? "fill-danger font-medium" : "fill-foreground")}>
              {bk.label}
            </text>
          </g>
        ))}
        {after && (
          <g>
            <path d={`M ${x(8.4)} ${H - 6} Q ${x(8.6)} ${TOP + ROW + 4} ${x(8.75)} ${TOP + ROW + 6}`} fill="none" stroke="var(--ai-1)" strokeWidth={1.75} strokeDasharray="4 4" />
            <text x={x(8.05)} y={H - 4} className="fill-ai-1 text-[10px] font-medium">
              Pads from Northgate · on the 9:30 shuttle
            </text>
          </g>
        )}
      </svg>
      <figcaption className="mt-3 grid grid-cols-3 gap-3 border-t border-border pt-3 text-xs">
        <div>
          <div className="text-fg-3">Idle bay time</div>
          <div className={cn("font-mono text-base font-semibold tabular", after ? "text-ok" : "text-danger")}>{after ? "0 h" : "2.5 h"}</div>
        </div>
        <div>
          <div className="text-fg-3">Found the shortage</div>
          <div className="font-mono text-base font-semibold text-foreground tabular">{after ? "at booking" : "at the lift"}</div>
        </div>
        <div>
          <div className="text-fg-3">Extra jobs fit</div>
          <div className="font-mono text-base font-semibold text-foreground tabular">{after ? "+3" : "0"}</div>
        </div>
      </figcaption>
    </figure>
  )
}
