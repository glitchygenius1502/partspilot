import { AnimatePresence, motion, MotionConfig } from "motion/react"
import { useEffect, useRef, useState } from "react"

import { AnimatedValue } from "@/components/common/AnimatedValue"
import { cn } from "@/lib/utils"

/**
 * The whole idea in one picture: the same four bays, the same morning. Without PartsPilot the
 * brake job is found short at the lift and Bay 2 sits idle; with it, the pads come from the
 * sister store before the car arrives and the freed time fills. It plays the re-plan by itself
 * (the stall dissolves, the job stretches into its time, new work grows into the gaps), pauses
 * while someone reads it, and stays still for anyone who prefers reduced motion.
 */
const BAYS = ["Bay 1", "Bay 2", "Bay 3", "Express"]
const X0 = 86
const HOUR = 118
const ROW = 46
const TOP = 34
const CYCLE_S = 4.2
const x = (h: number) => X0 + (h - 8) * HOUR // h in hours since midnight

type Tone = "job" | "stall" | "new" | "pulled"
type Block = { id: string; bay: number; from: number; to: number; label: string; tone: Tone; order?: number }

const BEFORE: Block[] = [
  { id: "4460", bay: 0, from: 8, to: 10.2, label: "RO 4460 · 1,00,000 km service", tone: "job" },
  { id: "4466", bay: 0, from: 10.4, to: 11.8, label: "RO 4466", tone: "job" },
  { id: "4485", bay: 1, from: 8.25, to: 8.7, label: "RO 4485", tone: "job" },
  { id: "stall", bay: 1, from: 8.7, to: 11.2, label: "Waiting on brake pads", tone: "stall" },
  { id: "4452", bay: 2, from: 8, to: 9.1, label: "RO 4452", tone: "job" },
  { id: "oil-1", bay: 3, from: 8.1, to: 8.9, label: "Oil", tone: "job" },
  { id: "oil-2", bay: 3, from: 10.6, to: 11.5, label: "Oil", tone: "job" },
]
const AFTER: Block[] = [
  { id: "4460", bay: 0, from: 8, to: 10.2, label: "RO 4460 · 1,00,000 km service", tone: "job" },
  { id: "4466", bay: 0, from: 10.4, to: 11.8, label: "RO 4466", tone: "job" },
  { id: "4485", bay: 1, from: 8.25, to: 9.85, label: "RO 4485 · brakes", tone: "job" },
  { id: "recon", bay: 1, from: 10, to: 11.6, label: "Recon I-1023", tone: "pulled", order: 2 },
  { id: "4452", bay: 2, from: 8, to: 9.1, label: "RO 4452", tone: "job" },
  { id: "walk-in", bay: 2, from: 9.25, to: 10.5, label: "Walk-in", tone: "new", order: 1 },
  { id: "oil-1", bay: 3, from: 8.1, to: 8.9, label: "Oil", tone: "job" },
  { id: "oil-pulled", bay: 3, from: 9.0, to: 9.9, label: "Oil · pulled in", tone: "pulled", order: 3 },
  { id: "oil-2", bay: 3, from: 10.6, to: 11.5, label: "Oil", tone: "job" },
]

const FILL: Record<Tone, string> = {
  job: "var(--surface-3)",
  stall: "url(#stall)",
  new: "color-mix(in oklab, var(--brand) 22%, var(--surface))",
  pulled: "color-mix(in oklab, var(--brand) 22%, var(--surface))",
}
const EASE = [0.16, 1, 0.3, 1] as const

function reducedMotion() {
  return typeof window !== "undefined" && window.matchMedia("(prefers-reduced-motion: reduce)").matches
}

export function HeroBoard({ className, onChange }: { className?: string; onChange?: (after: boolean) => void }) {
  const [after, setAfter] = useState(false)
  const report = useRef(onChange)
  report.current = onChange
  useEffect(() => report.current?.(after), [after])
  const [auto, setAuto] = useState(() => !reducedMotion())
  const [hold, setHold] = useState(false) // someone is reading it: the cycle waits
  const [cycle, setCycle] = useState(0)
  const blocks = after ? AFTER : BEFORE
  const W = x(12) + 16
  const H = TOP + BAYS.length * ROW + 30
  return (
    <MotionConfig reducedMotion="user">
      <figure
        className={cn("rounded-xl border border-border bg-surface p-4 shadow-float", className)}
        onMouseEnter={() => setHold(true)}
        onMouseLeave={() => setHold(false)}
      >
        <div className="mb-3 flex items-center justify-between gap-3">
          <div className="relative inline-flex rounded-md border border-border p-0.5 text-xs" role="radiogroup" aria-label="Compare">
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
                  "relative rounded-sm px-2.5 py-1 font-medium transition-colors",
                  after === v ? (v ? "text-primary-foreground" : "text-foreground") : "text-fg-3 hover:text-foreground"
                )}
              >
                {after === v && (
                  <motion.span
                    layoutId="hero-compare"
                    className={cn("absolute inset-0 rounded-sm", v ? "bg-brand" : "bg-surface-3")}
                    transition={{ type: "spring", stiffness: 500, damping: 38 }}
                  />
                )}
                <span className="relative">{v ? "With PartsPilot" : "Without"}</span>
              </button>
            ))}
            {auto && (
              // How long until it plays the other side; pauses while hovered.
              <span className="absolute inset-x-1 -bottom-1.5 h-px overflow-hidden rounded-full bg-border" aria-hidden="true">
                <span
                  key={cycle}
                  className="block h-full origin-left bg-brand [animation:hero-progress_var(--cycle)_linear_forwards]"
                  style={{ ["--cycle" as string]: `${CYCLE_S}s`, animationPlayState: hold ? "paused" : "running" }}
                  onAnimationEnd={() => {
                    setAfter((a) => !a)
                    setCycle((c) => c + 1)
                  }}
                />
              </span>
            )}
          </div>
          <span className="font-mono text-2xs text-fg-3 tabular">Downtown · 8 AM–12 PM</span>
        </div>
        <svg
          viewBox={`0 0 ${W} ${H}`}
          className="w-full"
          role="img"
          aria-label={after ? "With PartsPilot: no idle bay; three extra jobs fit" : "Without: Bay 2 sits idle for 2.5 hours waiting on brake pads"}
        >
          <defs>
            <pattern id="stall" width="7" height="7" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
              <rect width="7" height="7" fill="var(--danger-soft)" />
              <line x1="0" y1="0" x2="0" y2="7" stroke="var(--danger)" strokeWidth="1.4" opacity="0.55" />
            </pattern>
            <filter id="glow" x="-20%" y="-40%" width="140%" height="180%">
              <feGaussianBlur stdDeviation="3" />
            </filter>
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
          <AnimatePresence initial={false}>
            {blocks.map((bk) => {
              const left = x(bk.from) + 1
              const width = Math.max(4, x(bk.to) - x(bk.from) - 2)
              const y = TOP + bk.bay * ROW + 6
              const fresh = bk.tone === "new" || bk.tone === "pulled"
              const delay = after && bk.order ? 0.45 + bk.order * 0.18 : after && bk.id === "4485" ? 0.15 : 0
              return (
                <motion.g
                  key={bk.id}
                  exit={{ opacity: 0, transition: { duration: 0.3 } }}
                  initial={{ opacity: 0 }}
                  animate={{ opacity: 1, transition: { duration: 0.25, delay } }}
                >
                  {fresh && after && (
                    <motion.rect
                      x={left}
                      y={y}
                      height={ROW - 12}
                      rx={5}
                      fill="var(--brand)"
                      filter="url(#glow)"
                      initial={{ width: 0, opacity: 0.55 }}
                      animate={{ width, opacity: [0.55, 0.55, 0] }}
                      transition={{ duration: 1.1, delay, ease: EASE }}
                    />
                  )}
                  <motion.rect
                    x={left}
                    y={y}
                    height={ROW - 12}
                    rx={5}
                    fill={FILL[bk.tone]}
                    stroke={bk.tone === "stall" ? "var(--danger)" : bk.tone === "job" ? "var(--border-strong)" : "var(--brand)"}
                    strokeOpacity={bk.tone === "stall" ? 0.6 : 1}
                    initial={{ width: fresh ? 0 : width }}
                    animate={{ width }}
                    exit={{ width: bk.tone === "stall" ? 0 : width }}
                    transition={{ duration: 0.7, delay, ease: EASE }}
                  />
                  <motion.text
                    x={x(bk.from) + 9}
                    y={TOP + bk.bay * ROW + 28}
                    initial={{ opacity: 0 }}
                    animate={{ opacity: 1 }}
                    transition={{ duration: 0.3, delay: delay + (fresh ? 0.35 : 0) }}
                    className={cn("text-[11px]", bk.tone === "stall" ? "fill-danger font-medium" : "fill-foreground")}
                  >
                    {bk.label}
                  </motion.text>
                </motion.g>
              )
            })}
          </AnimatePresence>
          <AnimatePresence>
            {after && (
              <motion.g key="route" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} transition={{ duration: 0.5, delay: 0.1 }}>
                {/* The pads on their way: the dashes flow from Northgate to the bay. */}
                <path
                  d={`M ${x(8.4)} ${H - 6} Q ${x(8.6)} ${TOP + ROW + 4} ${x(8.75)} ${TOP + ROW + 6}`}
                  fill="none"
                  stroke="var(--ai-1)"
                  strokeWidth={1.75}
                  strokeDasharray="4 4"
                  className="motion-safe:[animation:dash_1.1s_linear_infinite]"
                />
                <text x={x(8.05)} y={H - 4} className="fill-ai-1 text-[10px] font-medium">
                  Pads from Northgate · on the 9:30 shuttle
                </text>
              </motion.g>
            )}
          </AnimatePresence>
        </svg>
        <figcaption className="mt-3 grid grid-cols-3 gap-3 border-t border-border pt-3 text-xs">
          <div>
            <div className="text-fg-3">Idle bay time</div>
            <div className={cn("font-mono text-base font-semibold tabular transition-colors duration-500", after ? "text-ok" : "text-danger")}>
              <AnimatedValue value={after ? "0 h" : "2.5 h"} />
            </div>
          </div>
          <div>
            <div className="text-fg-3">Found the shortage</div>
            <div className="font-mono text-base font-semibold text-foreground tabular">{after ? "at booking" : "at the lift"}</div>
          </div>
          <div>
            <div className="text-fg-3">Extra jobs fit</div>
            <div className={cn("font-mono text-base font-semibold tabular transition-colors duration-500", after ? "text-ok" : "text-foreground")}>
              <AnimatedValue value={after ? "3" : "0"} />
            </div>
          </div>
        </figcaption>
      </figure>
    </MotionConfig>
  )
}
