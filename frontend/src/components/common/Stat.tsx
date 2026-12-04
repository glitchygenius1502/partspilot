import type { Icon } from "@phosphor-icons/react"
import { AnimatePresence, motion } from "motion/react"
import { useEffect, useState } from "react"

import { cn } from "@/lib/utils"

import { AnimatedValue, type Delta } from "./AnimatedValue"

const TONE = { danger: "text-danger", warn: "text-warn", ok: "text-ok" } as const

/**
 * A headline number in a page's stat strip: a label, the value, and a short hint. The value rolls
 * when it changes; with `better`, the change also shows for a moment as a delta, green when it
 * moved the right way, so the effect of a re-plan is visible where the number lives.
 */
export function Stat({
  label,
  value,
  hint,
  tone,
  better,
  icon: StatIcon,
}: {
  icon?: Icon
  label: string
  value: string
  hint?: string
  tone?: keyof typeof TONE
  better?: "up" | "down"
}) {
  const [delta, setDelta] = useState<(Delta & { key: number }) | null>(null)
  // The first value after loading isn't a change anyone made: only report changes after that.
  const [since] = useState(() => Date.now())
  const report = (d: Delta) => Date.now() - since > 2000 && setDelta({ ...d, key: Date.now() })
  useEffect(() => {
    if (!delta) return
    const t = window.setTimeout(() => setDelta(null), 2600)
    return () => window.clearTimeout(t)
  }, [delta])
  const good = delta && better ? (better === "down" ? delta.amount < 0 : delta.amount > 0) : null
  return (
    <div className="relative flex min-w-[190px] shrink-0 flex-col justify-center border-r border-border px-5 py-3">
      {tone && (
        // a hairline of the status colour along the top, brightest in the middle
        <span
          aria-hidden="true"
          className="absolute inset-x-0 top-0 h-px"
          style={{ background: `linear-gradient(90deg, transparent, var(--${tone}) 50%, transparent)` }}
        />
      )}
      <span className="flex h-4 items-center gap-1.5">
        {StatIcon && <StatIcon weight="duotone" className={cn("size-3.5", tone ? TONE[tone] : "text-fg-3")} aria-hidden="true" />}
        <span className="text-2xs font-medium tracking-wide whitespace-nowrap text-fg-3 uppercase">{label}</span>
        {/* The change shows beside the label, so nothing next to the number shifts. */}
        <AnimatePresence>
          {delta && (
            <motion.span
              key={delta.key}
              initial={{ opacity: 0, x: -4 }}
              animate={{ opacity: 1, x: 0 }}
              exit={{ opacity: 0 }}
              transition={{ duration: 0.25 }}
              className={cn("rounded-xs px-1 font-mono text-[0.625rem] leading-4 font-medium whitespace-nowrap tabular", good ? "bg-ok-soft text-ok" : "bg-danger-soft text-danger")}
            >
              {delta.text}
            </motion.span>
          )}
        </AnimatePresence>
      </span>
      <span className="mt-0.5 flex items-baseline gap-2">
        <span className={cn("font-mono text-[1.375rem] leading-7 font-semibold tracking-[-0.03em] tabular", tone ? TONE[tone] : "text-foreground")}>
          <AnimatedValue value={value} onDelta={better ? report : undefined} />
        </span>
        {hint && <span className="text-2xs whitespace-nowrap text-fg-3">{hint}</span>}
      </span>
    </div>
  )
}
